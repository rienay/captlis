import json
import os
import random
import re
import urllib.parse
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, request, render_template, send_from_directory
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

BASE_DIR = Path(__file__).resolve().parent


def _load_local_env() -> None:
    """Muat file .env lokal jika ada (tidak menimpa env var dari hosting)."""
    env_path = BASE_DIR / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_local_env()


def extract_product_from_url(url: str) -> dict:
    """
    Ekstrak nama produk, gambar, dan harga dari tautan Shopee / TikTok / URL umum.
    Jika situs memblokir scraper (mis. Cloudflare/anti-bot), otomatis ekstrak nama produk dari slug URL!
    """
    url = url.strip()
    result = {
        "title": "",
        "description": "",
        "image": "",
        "price": "",
        "source": "URL",
        "url": url,
    }

    if not url.startswith("http"):
        result["title"] = url
        result["source"] = "Manual"
        return result

    parsed = urllib.parse.urlparse(url)
    domain = parsed.netloc.lower()
    if "shopee" in domain:
        result["source"] = "Shopee"
    elif "tiktok" in domain:
        result["source"] = "TikTok Shop"
    elif "tokopedia" in domain:
        result["source"] = "Tokopedia"

    # 1. Coba fetch metadata HTML menggunakan Social Preview User-Agent (WhatsApp / Telegram)
    #    agar shortlink Shopee/TikTok langsung membuka OpenGraph title, description, dan image!
    ua_list = [
        "WhatsApp/2.23.20.0 A",
        "TelegramBot (like TwitterBot)",
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
    ]
    final_url = url
    connected_ok = False  # True kalau minimal 1 percobaan HTTP benar-benar nyampe ke server (apa pun hasilnya)
    for ua in ua_list:
        headers = {
            "User-Agent": ua,
            "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
        }
        try:
            resp = requests.get(url, headers=headers, timeout=8, allow_redirects=True)
            connected_ok = True
            final_url = resp.url
            result["url"] = final_url
            if resp.status_code == 200 and "<html" in resp.text.lower():
                soup = BeautifulSoup(resp.text, "html.parser")
                og_title = soup.find("meta", property="og:title")
                og_desc = soup.find("meta", property="og:description")
                og_img = soup.find("meta", property="og:image")

                raw_title = ""
                if og_title and og_title.get("content"):
                    raw_title = og_title["content"].strip()
                elif soup.title and soup.title.string:
                    raw_title = soup.title.string.strip()

                if raw_title:
                    # Bersihkan prefix "Jual " dan suffix "| Shopee Indonesia"
                    clean_t = re.sub(r"^Jual\s+", "", raw_title, flags=re.IGNORECASE)
                    clean_t = re.sub(r"\s*\|\s*Shopee.*$", "", clean_t, flags=re.IGNORECASE).strip()
                    if (
                        clean_t
                        and "shopee" not in clean_t.lower()[:12]
                        and "login" not in clean_t.lower()
                        and "captcha" not in clean_t.lower()
                        and "halaman tidak tersedia" not in clean_t.lower()
                    ):
                        result["title"] = clean_t

                if og_desc and og_desc.get("content"):
                    result["description"] = og_desc["content"].strip()
                if og_img and og_img.get("content"):
                    result["image"] = og_img["content"].strip()

                if result["title"]:
                    break
        except Exception:
            continue

    # 2. Fallback cerdas: parsing slug URL Shopee / TikTok / Tokopedia
    # PENTING: fallback ini HANYA boleh jalan kalau "final_url" beneran hasil redirect ke
    # halaman produk asli (atau minimal sempat konek ke server). Kalau koneksi gagal TOTAL
    # (connected_ok masih False) dan link-nya adalah link pendek, "final_url" masih sama
    # persis dengan link pendek aslinya — mengambil slug dari situ cuma akan menghasilkan
    # kode acak link pendeknya sendiri (bukan nama produk), jadi harus diskip dan minta
    # user ketik manual saja.
    short_link_hosts = {
        "s.shopee.co.id", "shp.ee", "shopee.link",
        "vt.tiktok.com", "vm.tiktok.com", "va.tiktok.com",
    }
    original_host = urllib.parse.urlparse(url).netloc.lower()
    is_unresolved_short_link = (
        original_host in short_link_hosts and final_url == url and not connected_ok
    )

    ignored_slugs = {"opaanlp", "product", "universal-link", "share", "item", "detail", "shop"}
    if not result["title"] and not is_unresolved_short_link:
        path = urllib.parse.unquote(urllib.parse.urlparse(final_url).path).strip("/")
        # Pola Shopee: Nama-Produk-Keren-i.12345.67890
        m_shopee = re.match(r"^(.+?)-i\.\d+\.\d+", path)
        if m_shopee:
            slug = m_shopee.group(1)
            if slug.lower() not in ignored_slugs:
                result["title"] = slug.replace("-", " ").strip()
        elif path:
            # Ambil segmen terpanjang yang bukan angka saja dan bukan kata routing
            segments = [
                s for s in path.split("/")
                if s and not s.isdigit() and len(s) > 4 and s.lower() not in ignored_slugs
            ]
            if segments:
                best = max(segments, key=len)
                best = re.sub(r"[-_]+", " ", best)
                best = re.sub(r"\.(html|php)$", "", best, flags=re.I).strip()
                if len(best) > 3 and best.lower() not in ignored_slugs:
                    result["title"] = best.title()

    if not result["title"]:
        result["need_manual_title"] = True
        result["message"] = (
            f"Link {result['source']} terdeteksi! Karena link pendek diproteksi anti-bot, "
            "silakan ketik nama produknya di kolom 'Nama Produk'."
        )

    return result


def build_prompt(payload: dict) -> str:
    product_name = payload.get("product_name", "").strip() or "Produk Viral"
    product_desc = payload.get("product_description", "").strip()
    product_price = payload.get("price", "").strip()
    extra_notes = payload.get("special_request", "").strip() or payload.get("notes", "").strip()
    target_audience = payload.get("target_audience", "").strip()
    mode = payload.get("mode", "affiliate")
    mood = payload.get("mood", "problem_solution")
    duration = payload.get("duration", "30s")
    thread_length = int(payload.get("thread_length", 3))

    angle_seeds = [
        "Sudut cerita: kejadian ngeselin/masalah sepele sebelum berangkat atau beraktivitas yang bikin mood rusak, lalu ketemu solusi tak terduga.",
        "Sudut cerita: trauma pernah zonk beli barang serupa sebelumnya, sempat ragu, tapi pas dicoba langsung kaget sama kualitasnya.",
        "Sudut cerita: momen dipuji teman/orang terdekat atau ditanyain 'beli di mana?' karena hasilnya kelihatan mahal/rapi banget.",
        "Sudut cerita: awalnya cuma iseng checkout atau beli buat cadangan, eh malah jadi andalan yang paling sering dipakai tiap hari.",
        "Sudut cerita: masalah kenyamanan harian (gerah, kaku, ribet, boros waktu) yang akhirnya beres gara-gara produk ini.",
    ]
    chosen_angle = random.choice(angle_seeds)

    mood_map = {
        "hook_ringkas": "Hook Ringkas (kalimat pembuka singkat, nampol, langsung bikin penasaran dalam 1 baris)",
        "hook_kejutan": "Hook Kejutan (fakta mengejutkan / plot twist di awal biar orang berhenti scroll)",
        "storytelling": "Bercerita (cerita pengalaman pribadi atau kisah nyata yang relate & menyentuh)",
        "review_jujur": "Review Jujur (gaya ulasan jujur apa adanya, sebutkan kelebihan nyata tanpa lebay)",
        "problem_solution": "Masalah-Penyelesaian (Problem-Agitate-Solve: sebutkan masalah nyata audiens lalu hadirkan produk ini sebagai penyelamatnya)",
        "fomo": "FOMO / Urgent (bikin pembaca takut kehabisan, rugi kalau nggak beli sekarang, tekankan promo/stok terbatas)",
        "educational": "Tips Edukasi (bagikan tips/insight bermanfaat yang relate, lalu selipkan produk secara halus)",
        "pov": "POV (Point of View: cerita sudut pandang orang pertama yang relatable & bikin penasaran)",
        "myth_buster": "Patah Mitos (bongkar mitos/kesalahpahaman umum, lalu tunjukkan fakta yang benar dengan produk ini)",
        "dupe": "Dupe / Perbandingan (bandingkan dengan produk mahal/alternatif lain, tunjukkan kenapa ini jauh lebih worth it)",
    }
    mode_map = {
        "affiliate": "Mode Affiliate: Fokus mempromosikan produk agar orang klik link affiliate / keranjang kuning tanpa terasa kaku.",
        "organic": "Mode Organik: Fokus membangun personal branding, memancing komentar, diskusi, dan share.",
        "business": "Mode Bisnis: Sudut pandang pemilik bisnis/brand sendiri yang menawarkan produk/jasa secara autentik.",
        "idea": "Mode Idea Konten: Berikan sudut pandang segar, unik, dan kreatif untuk produk/topik top agar viral.",
    }

    desc_info = f"Detail / Deskripsi Produk dari Link: {product_desc[:400]}" if product_desc else ""
    price_info = f"Harga/Promo: {product_price}" if product_price else ""
    notes_info = f"Permintaan Khusus: {extra_notes}" if extra_notes else ""
    audience_info = f"Target Audiens: {target_audience}" if target_audience else ""

    return f"""Kamu adalah AI Copywriter & Content Strategist kelas dunia (seperti ViralKaya).
Tugasmu: Buat skrip konten viral siap posting dalam format JSON murni (tanpa markdown ```json) menggunakan **Bahasa Indonesia** yang natural, santai, dan engaging.

Topik / Produk: {product_name}
{desc_info}
{price_info}
{notes_info}
{audience_info}
Mode Konten: {mode_map.get(mode, mode_map['affiliate'])}
Mood / Style: {mood_map.get(mood, mood_map['problem_solution'])}
{chosen_angle}
Durasi Video TikTok: {duration}
Panjang Chain Threads: {thread_length} post (1 post utama + {max(0, thread_length - 1)} replies berurutan)

ATURAN KETAT GAYA BAHASA & STORYTELLING (WAJIB DIPATUHI):
1. Tulis persis seperti ORANG INDONESIA ASLI ngetik curhatan di HP (pakai "aku", "sumpah", "eh ternyata", "beneran deh", "nyaman pol", "mana harganya segitu doang"). Buat variasi diksi yang segar dan JANGAN mengulang-ulang kalimat klise.
2. DILARANG KERAS pakai tanda hubung panjang "—" (em-dash), kalimat kaku ala AI/iklan ("jauh lebih praktis", "beneran fungsional", "solusi terbaik", "link affiliate-ku", "sesuaikan kebutuhanmu").
3. Harus nyambung SPESIFIK dengan jenis barang & detail dari link produk di atas (kalau atasan/blouse bahas soal model lengan/bahan adem/nggak nerawang/mix & match; kalau celana/rok bahas potongan pinggang/kaki/bahan/mix & match; kalau skincare bahas kulit; kalau makanan bahas rasa/lapar).
4. KHUSUS THREADS ("threads"):
   - Post pertama (Post Utama): Buka dengan HOOK KUAT berisi permasalahan nyata yang bikin orang berhenti scroll & merasa "relate banget!" — JANGAN sebut nama produk atau jualan di Post Utama!
   - Reply tengah: Cerita jujur pas barangnya dateng dan dicoba sendiri (sebut nama barang + keunggulan spesifik dari deskripsi produk dengan gaya santai).
   - Reply terakhir: Spill tempat belinya dengan gaya teman ("nih yang kemarin pada nanyain belinya di mana, aku dapet di sini ya:" tanpa bahasa jualan). JANGAN tulis atau mengarang URL/link apa pun (seperti https://shopee.co.id/...) di mana pun dalam teks, karena link produk asli akan disisipkan otomatis oleh sistem.
5. "shopee": caption + hashtag WAJIB maksimal 145 karakter total.
6. "tiktok": sesuaikan panjang skrip dengan durasi {duration}, gaya ngomong santai depan kamera. Sertakan hook, script lengkap dengan timestamp, cta, dan caption + tagar.
7. "threads": buat array "posts" berisi TEPAT {thread_length} string (Post utama + replies berantai).
8. "facebook": buat postingan Facebook gaya curhat pengalaman pribadi yang ngajak orang komentar.
9. Balas HANYA dengan JSON valid:
{{
  "tiktok": {{
    "hook": "...",
    "script": "...",
    "cta": "...",
    "caption": "..."
  }},
  "threads": {{
    "posts": ["Post 1...", "Reply 1...", ...]
  }},
  "facebook": {{
    "post": "..."
  }},
  "shopee": {{
    "caption": "..."
  }}
}}"""


def _parse_json_text(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
    return json.loads(cleaned)


def call_gemini_api(prompt: str, api_key: str) -> dict | None:
    for model in ("gemini-flash-latest", "gemini-2.0-flash"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            resp = requests.post(
                url,
                headers={"Content-Type": "application/json", "X-goog-api-key": api_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"},
                },
                timeout=12,
            )
            if resp.status_code == 200:
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return _parse_json_text(text)
        except Exception:
            pass
    return None


def call_groq_api(prompt: str, api_key: str) -> dict | None:
    for model in ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b"):
        try:
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.85,
                    "response_format": {"type": "json_object"},
                },
                timeout=20,
            )
            if resp.status_code == 200:
                text = resp.json()["choices"][0]["message"]["content"]
                return _parse_json_text(text)
        except Exception:
            pass
    return None


def call_pollinations_free(prompt: str) -> dict | None:
    """Endpoint AI gratis tanpa API Key."""
    try:
        resp = requests.post(
            "https://text.pollinations.ai/",
            json={
                "messages": [
                    {"role": "system", "content": "Always respond with valid JSON only, no markdown fences."},
                    {"role": "user", "content": prompt},
                ],
                "model": "openai",
                "jsonMode": True,
            },
            timeout=20,
        )
        if resp.status_code == 200:
            raw = resp.text.strip()
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE).strip()
            return json.loads(raw)
    except Exception:
        pass
    return None


def generate_smart_fallback(payload: dict) -> dict:
    """
    Generator Skrip Lokal Cerdas Bahasa Indonesia (100% Gratis & Selalu Jalan)
    mendukung 6 Mood/Style, Durasi Video, 1/3/5/10 Thread Chain, Special Request & Target Audience.
    """
    name = payload.get("product_name", "").strip() or "produk ini"
    price = payload.get("price", "").strip()
    special = (payload.get("special_request", "") or payload.get("notes", "")).strip()
    audience = payload.get("target_audience", "").strip()
    mode = payload.get("mode", "affiliate")
    mood = payload.get("mood", "problem_solution")
    duration = payload.get("duration", "30s")
    thread_length = int(payload.get("thread_length", 3))

    price_str = f" (cuma {price})" if price else ""
    spec_str = f" {special}." if special else ""
    aud_str = f" Buat {audience}," if audience else ""

    hooks = {
        "hook_ringkas": f"Nyesel banget baru tahu {name} sebagus ini! ✨",
        "hook_kejutan": f"Gila sih, nggak nyangka {name}{price_str} hasilnya bisa sebagus ini! ⚡",
        "storytelling": f"Awalnya aku juga capek banget ngadepin masalah ini tiap hari, sampai akhirnya nemu {name}... 📖",
        "review_jujur": f"Review jujur setelah pakai {name}{price_str} — beneran worth it atau cuma hype? Ini faktanya 💬",
        "problem_solution": f"Sering kesel gara-gara masalah ini?{aud_str} Jujurly {name} ini beneran penyelamat banget! 🎯",
        "fomo": f"STOP SCROLL! Jangan sampai nyesel kehabisan {name}{price_str}, stoknya cepet banget ludes! 🔥",
        "educational": f"3 alasan kenapa orang-orang mulai beralih ke {name} daripada beli yang mahal 💡",
        "pov": f"POV: Akhirnya nemu {name} yang kualitasnya di luar ekspektasi tapi harga masih aman 🎬✨",
        "myth_buster": f"Banyak yang mikir barang bagus pasti mahal. Salah besar! Lihat dulu {name}{price_str} ini 🧨",
        "dupe": f"Nggak perlu keluar budget jutaan! {name}{price_str} ini beneran dupe paling worth it! ⚖️✨",
    }
    hook = hooks.get(mood, hooks["problem_solution"])

    if mode == "organic":
        cta = "Menurut kamu gimana? Pernah ngalamin hal yang sama? Tulis di komentar ya! 👇"
        fb_cta = "Setuju nggak? Yuk sharing pengalaman kamu di kolom komentar!"
    elif mode == "business":
        cta = "Mau tanya stok atau order langsung? Klik link di bio sekarang ya! 🛍️"
        fb_cta = "Langsung klik link pemesanan atau chat admin sebelum promo berakhir!"
    else:
        cta = "Langsung klik keranjang kuning / link di bio sebelum kehabisan stoknya! 🛒✨"
        fb_cta = "Cek link produk aslinya di kolom komentar / bio sebelum harga balik normal!"

    # Durasi TikTok
    if duration == "2 min":
        body_detail = (
            f"[0-5 detik | Hook Visual: Close-up {name}]\n\"{hook}\"\n\n"
            f"[5-40 detik | Cerita & Masalah]\n\"{aud_str.strip()} Awalnya aku juga ragu dan sering kecewa sama produk sejenis. "
            f"Tapi setelah tahu detailnya,{spec_str} ternyata ini beda banget.\"\n\n"
            f"[40-95 detik | Demo Lengkap & Keunggulan]\n\"Coba lihat sendiri kualitas bahannya.{price_str} "
            f"Dipakai harian super nyaman, awet, dan beneran ngebantu banget bikin aktivitas lebih praktis.\"\n\n"
            f"[95-120 detik | Closing & CTA]\n\"{cta}\""
        )
    elif duration == "1 min":
        body_detail = (
            f"[0-3 detik | Hook]\n\"{hook}\"\n\n"
            f"[3-25 detik | Masalah & Solusi]\n\"Buat yang sering ribet sama masalah harian,{spec_str} "
            f"{name}{price_str} ini langsung jadi solusi paling praktis.\"\n\n"
            f"[25-48 detik | Pembuktian]\n\"Detailnya rapi, gampang dipakai, dan harganya ramah banget di kantong.\"\n\n"
            f"[48-60 detik | CTA]\n\"{cta}\""
        )
    else:  # 30s
        body_detail = (
            f"[0-3 detik | Close-up {name}]\n\"{hook}\"\n\n"
            f"[3-20 detik | Demo Cepat]\n\"Lihat deh detailnya.{spec_str} Asli ini worth it banget{price_str} dan kepake tiap hari.\"\n\n"
            f"[20-30 detik | CTA]\n\"{cta}\""
        )

    tiktok = {
        "hook": hook,
        "script": body_detail,
        "cta": cta,
        "caption": f"{hook}\n\n{cta}\n\n#racunshopee #tiktokaffiliate #spillproduk #fypindonesia",
    }

    # Deteksi kategori produk dengan word-boundary agar "tas" tidak cocok ke "atasan"
    def _has_word(text: str, words: list[str]) -> bool:
        pattern = r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b"
        return bool(re.search(pattern, text))

    n_low = name.lower()
    if _has_word(n_low, ["celana", "jeans", "kulot", "chino", "cargo", "legging", "palazzo", "jogger", "trousers", "pants", "shorts", "rok", "skirt"]):
        cat = "bottoms"
    elif _has_word(n_low, ["dress", "gamis", "tunik", "abaya", "jumpsuit", "overall"]):
        cat = "dress"
    elif _has_word(n_low, ["hijab", "kerudung", "pashmina", "bergo", "khimar", "mukena"]):
        cat = "hijab"
    elif _has_word(n_low, ["sepatu", "sandal", "heels", "sneakers", "loafers", "flatshoes", "boots"]):
        cat = "footwear"
    elif _has_word(n_low, ["tas", "ransel", "totebag", "slingbag", "dompet", "clutch"]):
        cat = "bag"
    elif _has_word(n_low, ["atasan", "top", "baju", "kaos", "kemeja", "blouse", "cardigan", "hoodie", "jaket", "sweater", "knit", "vest", "blazer", "outer", "outfit"]):
        cat = "fashion"
    elif _has_word(n_low, ["serum", "cream", "toner", "sunscreen", "lip", "cushion", "bedak", "masker", "sabun", "lotion", "skincare", "parfum"]):
        cat = "beauty"
    elif _has_word(n_low, ["makan", "ayam", "snack", "keripik", "sambal", "kopi", "teh", "coklat", "kue", "frozen", "mie"]):
        cat = "food"
    else:
        cat = "general"

    if cat == "bottoms":
        item_word = "rok" if any(k in n_low for k in ["rok", "skirt"]) else "celana"
        story_openers = {
            "hook_ringkas": f"Wargaaa~\nPaling males tuh pas udah siap mau pergi tapi bingung nyari {item_word} yang potongannya pas dan nyaman dipakai 😭\n\nKemarin iseng checkout satu {item_word} random, eh malah kepake terus tiap minggu.",
            "hook_kejutan": f"GAK NYANGKA BISA DAPET {item_word.upper()} SECAKEP INI WARGA THREADS 😭😭\n\nTadinya cuma dilirik doang karena takut bahannya kaku atau kekecilan, eh pas paketnya dateng dan dicoba... kok jatuhnya bagus banget di kaki??",
            "storytelling": f"Izin racun dikit ya kakk 🙏😆\n\nAwalnya aku tuh susah banget nyari {item_word} yang bahannya adem, nggak kaku, tapi tetep bikin kaki kelihatan jenjang. Kemarin iseng nyoba satu yang lewat di beranda, dan ternyata...",
            "review_jujur": f"Banyak yang nanya {item_word} model gini tuh aslinya nerawang atau jahitannya gampang robek nggak sih.\n\nIni review jujur dari aku yang udah beli dan coba pakai sendiri seharian:",
            "problem_solution": f"Capek banget nggak sih tiap mau hangout atau ngampus tuh bingung milih {item_word} yang nyaman buat gerak tapi tetep rapi 😩\n\nUntung kemarin sempet nemu satu yang beneran nyelametin outfit.",
            "fomo": f"Pantesan warna sama ukuran yang paling bagus cepet banget habisnya 😭\n\nPas {item_word}-nya nyampe dan aku cobain depan kaca, baru paham kenapa pada rebutan.",
            "educational": f"Tips biar nggak zonk lagi pas beli {item_word} online:\n\nJangan cuma lihat foto modelnya doang, tapi cek lingkar pinggang, panjangnya, sama jatuh kainnya.\nKemarin aku baru nemu satu yang potongannya pas banget:",
            "pov": f"POV: Niatnya cuma beli {item_word} cadangan di lemari, eh malah jadi yang paling sering dicuci gara-gara dipake terus wkwkwk 😭",
            "myth_buster": f"Dulu aku kira kalau mau {item_word} yang cuttingannya rapi dan bikin kelihatan jenjang tuh harus beli di mall yang ratusan ribu.\n\nTernyata nggak juga sih, kemarin baru nemu buktinya sendiri:",
            "dupe": f"Hampir aja kemarin beli {item_word} di mall yang harganya tiga kali lipat lebih mahal 😭\n\nUntung sempet lihat versi onlinenya dulu, pas dicoba ternyata cuttingan sama bahannya mirip banget!",
        }
        story_middles = [
            f"Ini aku lagi ngomongin {name}{price_str}.{spec_str}\n\nBahannya adem dan nggak kaku, pas dipakai duduk atau jalan juga lega banget, jahitannya rapi.",
            f"Modelnya gampang banget dipaduin sama atasan apa aja — kaos polos, kemeja, blouse, atau cardigan masuk semua{(' buat ' + audience) if audience else ''}.\n\nDipakai buat santai masuk, buat agak formal juga masih kelihatan niat. Yang udah cobain, share dong... ini termasuk best deal apa gimana?",
            f"Kemarin pas aku pakai keluar aja sampai ada temen yang nanya belinya di mana, soalnya kelihatan kayak {item_word} mahal padahal harganya masih aman banget di kantong.",
            f"Kayaknya aku bakalan checkout warna lain lagi sih sebelum stoknya keburu habis wkwk 🤭",
        ]
    elif cat == "dress":
        story_openers = {
            "hook_ringkas": "Wargaaa~\nPaling seneng kalau nemu outfit yang tinggal slup langsung rapi tanpa ribet mikirin atasan bawahan 😭\n\nKemarin iseng checkout satu ini, eh malah kepake terus tiap minggu.",
            "hook_kejutan": "GAK NYANGKA BISA DAPET YANG SECAKEP INI WARGA THREADS 😭😭\n\nTadinya takut bahannya nerawang atau kependekan, eh pas paketnya dateng dan dicoba... kok jatuhnya anggun banget di badan??",
            "storytelling": "Izin racun dikit ya kakk 🙏😆\n\nAwalnya aku tuh paling susah nyari yang bahannya adem tapi tetep kelihatan rapi buat acara. Kemarin iseng nyoba satu yang lewat di beranda, dan ternyata...",
            "review_jujur": "Banyak yang nanya model gini tuh aslinya nerawang atau gerah nggak sih.\n\nIni review jujur dari aku yang udah beli dan coba pakai sendiri seharian:",
            "problem_solution": "Capek banget nggak sih tiap mau pergi tuh bingung mix & match atasan sama bawahan 😩\n\nUntung kemarin sempet nemu satu yang tinggal pakai langsung rapi.",
            "fomo": "Pantesan warna yang paling bagus cepet banget ilangnya 😭\n\nPas barangnya nyampe dan aku cobain depan kaca, baru paham kenapa pada rebutan.",
            "educational": "Tips biar nggak zonk pas beli online:\n\nCek panjang badan, lingkar dada, sama jenis kainnya biar nggak nerawang.\nKemarin aku baru nemu satu yang potongannya pas banget:",
            "pov": "POV: Niatnya cuma beli buat satu acara doang, eh malah jadi outfit andalan tiap keluar rumah wkwkwk 😭",
            "myth_buster": "Dulu aku kira kalau mau kelihatan rapi dan mahal tuh harus beli di butik yang ratusan ribu.\n\nTernyata nggak juga sih, kemarin baru nemu buktinya sendiri:",
            "dupe": "Hampir aja kemarin beli di mall yang harganya tiga kali lipat lebih mahal 😭\n\nUntung sempet lihat versi onlinenya dulu, pas dicoba ternyata jatuhnya mirip banget!",
        }
        story_middles = [
            f"Ini aku lagi ngomongin {name}{price_str}.{spec_str}\n\nBahannya adem, jatuh di badan, nggak nerawang, dan jahitannya rapi banget.",
            f"Tinggal dipaduin sama tas atau sepatu simpel aja udah langsung kelihatan niat{(' buat ' + audience) if audience else ''}.\n\nYang udah cobain, share dong... ini termasuk best deal apa gimana?",
            f"Kemarin pas aku pakai keluar aja sampai ada temen yang nanya belinya di mana, soalnya kelihatan mewah padahal harganya masih aman di kantong.",
            f"Kayaknya aku bakalan checkout warna lain lagi sih sebelum stoknya keburu habis wkwk 🤭",
        ]
    elif cat == "hijab":
        story_openers = {
            "hook_ringkas": "Wargaaa~\nSusah banget nyari yang gampang diatur dan nggak bikin gerah seharian, sampai akhirnya nemu satu ini 😭✨",
            "hook_kejutan": "GAK NYANGKA BISA DAPET YANG SEENAK INI DIPAKAI WARGA THREADS 😭😭\n\nTadinya mikir bakal licin atau lepek, eh pas dicoba... langsung tegak dan rapi seharian!",
            "storytelling": "Izin racun dikit ya kakk 🙏😆\n\nAwalnya aku sering kesel karena gampang berantakan pas kena angin. Kemarin iseng nyoba satu ini, dan ternyata...",
        }
        story_middles = [
            f"Ini aku lagi ngomongin {name}{price_str}.{spec_str}\n\nBahannya adem, lembut, gampang dibentuk, dan nggak bikin budek atau gerah.",
            f"Dipakai seharian{(' buat ' + audience) if audience else ''} tetep rapi dan nggak gampang kusut.",
            f"Kayaknya bakal koleksi warna netralnya sekalian sih sebelum kehabisan wkwk 🤭",
        ]
    elif cat == "footwear":
        story_openers = {
            "hook_ringkas": "Wargaaa~\nAkhirnya nemu alas kaki yang cakep tapi nggak bikin tumit lecet pas dipakai jalan jauh 😭✨",
            "hook_kejutan": "GAK NYANGKA EMPUKNYA SEGINI WARGA THREADS 😭😭\n\nTadinya kirain bakal keras pas baru dateng, eh pas dicoba jalan... enteng banget!",
            "storytelling": "Izin racun dikit ya kakk 🙏😆\n\nSering banget zonk beli alas kaki online gara-gara solnya keras. Kemarin iseng nyoba satu ini, dan ternyata...",
        }
        story_middles = [
            f"Ini aku lagi ngomongin {name}{price_str}.{spec_str}\n\nSolnya empuk, nggak licin, dan nyaman dipakai jalan lama tanpa bikin kaki pegal.",
            f"Modelnya gampang masuk ke outfit santai maupun rapi{(' buat ' + audience) if audience else ''}.",
            f"Harganya juga masih masuk akal banget dibanding kualitasnya yang seoke ini.",
        ]
    elif cat == "bag":
        story_openers = {
            "hook_ringkas": "Wargaaa~\nNemu tas yang kelihatannya compact tapi ternyata muat banyak barang harian 😭✨",
            "hook_kejutan": "GAK NYANGKA BAHANNYA TEBAL DAN RAPI SEGINI WARGA THREADS 😭😭\n\nTadinya kirain bakal tipis, eh pas dateng... kok jahitannya kokoh banget??",
            "storytelling": "Izin racun dikit ya kakk 🙏😆\n\nSusah nyari tas harian yang modelnya cakep tapi tetep fungsional. Kemarin iseng checkout satu ini, dan ternyata...",
        }
        story_middles = [
            f"Ini aku lagi ngomongin {name}{price_str}.{spec_str}\n\nJahitannya rapi, resletingnya lancar, dan muat barang-barang penting buat aktivitas harian.",
            f"Dipakai buat hangout atau kerja{(' buat ' + audience) if audience else ''} sama-sama masuk dan kelihatan niat.",
            f"Kayaknya bakal kepake terus tiap hari sih ini wkwk 🤭",
        ]
    elif cat == "fashion":
        story_openers = {
            "hook_ringkas": "Wargaaa~\nPaling males tuh pas udah siap mau pergi tapi bingung depan lemari gara-gara baju yang dipakai rasanya gitu-gitu aja 😭\n\nKemarin iseng checkout satu atasan random, eh malah kepake terus tiap minggu.",
            "hook_kejutan": "GAK NYANGKA BISA DAPET ATASAN SECAKEP INI WARGA THREADS 😭😭\n\nTadinya cuma dilirik doang karena mikir bahannya paling tipis, eh pas paketnya dateng dan dicoba... kok bagus banget jatuhnya??",
            "storytelling": "Izin racun dikit ya kakk 🙏😆\n\nAwalnya aku tuh susah banget nyari baju yang bahannya adem tapi tetep kelihatan rapi buat keluar. Kemarin iseng nyoba satu yang lewat di beranda, dan ternyata...",
            "review_jujur": "Banyak yang nanya baju model gini tuh aslinya nerawang atau jahitannya berantakan nggak sih.\n\nIni review jujur dari aku yang udah beli dan coba pakai sendiri seharian:",
            "problem_solution": "Capek banget nggak sih tiap mau hangout atau ngampus tuh ujung-ujungnya pakai baju itu-itu lagi gara-gara males mix & match 😩\n\nUntung kemarin sempet nemu satu yang beneran nyelametin outfit.",
            "fomo": "Pantesan warna yang paling bagus cepet banget ilangnya 😭\n\nPas barangnya nyampe dan aku cobain depan kaca, baru paham kenapa pada rebutan.",
            "educational": "Tips biar nggak zonk lagi pas beli baju online:\n\nJangan cuma lihat foto modelnya doang, tapi cek potongan bahu sama bahan kainnya.\nKemarin aku baru nemu satu yang potongannya pas banget di badan:",
            "pov": "POV: Niatnya cuma beli buat cadangan di lemari, eh malah jadi baju yang paling sering dicuci gara-gara dipake terus wkwkwk 😭",
            "myth_buster": "Dulu aku kira kalau mau kelihatan rapi dan mahal tuh bajunya harus beli di mall yang ratusan ribu.\n\nTernyata nggak juga sih, kemarin baru nemu buktinya sendiri:",
            "dupe": "Hampir aja kemarin beli di mall yang harganya tiga kali lipat lebih mahal 😭\n\nUntung sempet lihat versi onlinenya dulu, pas dicoba ternyata jatuhnya di badan mirip banget!",
        }
        story_middles = [
            f"Ini aku lagi ngomongin {name}{price_str}.{spec_str}\n\nBahannya adem, pas aku tarik-tarik juga jahitannya rapi nggak kelihatan bekas jahitan. Dipakai gerak juga enak, nggak bikin gerah sama sekali.",
            f"Modelnya gampang banget dipaduin sama celana jeans atau rok apa aja{(' buat ' + audience) if audience else ''}.\n\nDipakai buat santai masuk, buat agak formal juga masih kelihatan niat. Yang udah cobain, share dong... ini termasuk best deal apa gimana?",
            f"Kemarin pas aku pakai keluar aja sampai ada temen yang nanya belinya di mana, soalnya kelihatan kayak baju mahal padahal harganya masih aman banget di kantong.",
            f"Kayaknya aku bakalan checkout warna lain lagi sih sebelum stoknya keburu habis wkwk 🤭",
        ]
    elif cat == "beauty":
        story_openers = {
            "hook_ringkas": "Wargaaa~\nJujurly nyesel banget baru nyobain ini sekarang, padahal dari kemarin udah sliweran mulu di beranda 😭✨",
            "storytelling": "Izin racun dikit ya kakk 🙏😆\n\nAwalnya aku tuh paling takut gonta-ganti produk soalnya kulit gampang banget rewel. Tapi minggu lalu iseng nyoba satu ini gara-gara keracunan temen, eh ternyata...",
            "review_jujur": "Review jujur tanpa sponsor ya, soalnya banyak yang nanya ini beneran ngaruh atau cuma marketing doang.\n\nSetelah aku pakai rutin beberapa hari, ini yang kerasa di aku:",
        }
        story_middles = [
            f"Jadi yang aku pakai tuh {name}{price_str}.{spec_str}\n\nTeksturnya ringan banget, cepet nyerep dan nggak bikin lengket sama sekali pas dipakai harian.",
            f"Yang paling kerasa tuh hasilnya kelihatan lebih fresh dan nggak kusam lagi, padahal pemakaiannya juga simpel banget.",
            f"Untung cocok sih di aku, mana harganya masih masuk akal banget buat dipakai rutin.",
        ]
    elif cat == "food":
        story_openers = {
            "hook_ringkas": "Wargaaa~\nNyesel baru nyetok ini di rumah, beneran penyelamat banget pas lagi laper malem-malem tapi mager keluar 😭🔥",
            "storytelling": "Tiap pulang kerja capek tuh paling males kalau harus masak dari nol, tapi kalau jajan terus boncos juga.\n\nKemarin iseng nyoba nyetok satu ini di rumah, dan ternyata...",
        }
        story_middles = [
            f"Ternyata {name}{price_str} ini beneran seenak itu.{spec_str}\n\nTinggal siapin bentar langsung jadi, bumbunya berasa dan porsinya juga pas.",
            f"Sekarang di rumah wajib banget ada stoknya sih, soalnya orang rumah juga pada doyan semua wkwk.",
        ]
    else:
        story_openers = {
            "hook_ringkas": "Wargaaa~\nSumpah ya, nyesel banget kenapa nggak tahu dari dulu kalau ada barang kayak gini 😭\n\nKemarin iseng beli satu, eh malah kepake tiap hari.",
            "hook_kejutan": "GAK NYANGKA BISA DAPET BARANG SEBAGUS INI WARGA THREADS 😭⚡\n\nTadinya nggak ekspektasi tinggi pas checkout, eh pas barangnya dateng dan dicoba... lah kok kepake banget??",
            "storytelling": "Izin racun dikit ya kakk 🙏😆\n\nAwalnya aku sempet ragu mau beli soalnya takut cuma bagus di foto doang. Tapi minggu lalu nekat checkout satu buat dicoba sendiri, dan ternyata...",
            "review_jujur": "Banyak yang nanya ini beneran kepake atau cuma pajangan doang.\n\nIni cerita jujurnya setelah aku pakai sendiri di rumah:",
            "problem_solution": "Kesel banget nggak sih tiap ketemu masalah sepele kayak gini tuh bikin mood langsung berantakan 😩\n\nUntung kemarin nemu barang ini, beneran kebantu banget di rumah.",
            "fomo": "Pantesan dari kemarin lewat beranda mulu sampai stoknya cepet banget habis.\n\nPas udah dateng dan aku coba sendiri, baru paham kenapa orang pada suka.",
            "educational": "Dulu aku sering banget salah beli barang gara-gara nggak teliti lihat detailnya.\n\nSekarang baru kerasa bedanya pas nemu yang bener:",
            "pov": "POV: Niatnya cuma iseng nyoba satu, eh malah jadi kepake terus tiap hari di rumah wkwkwk 😭",
            "myth_buster": "Selama ini aku kira kalau mau dapet kualitas bagus tuh harus keluar duit banyak dulu.\n\nTernyata nggak juga sih, kemarin baru nemu buktinya sendiri:",
            "dupe": "Hampir aja kemarin beli yang harganya jauh lebih mahal 😭\n\nUntung sempet nemu ini dulu, pas dicoba ternyata kualitasnya nggak kalah sama sekali!",
        }
        story_middles = [
            f"Jadi ini tuh {name}{price_str}.{spec_str}\n\nPas barangnya nyampe dan langsung aku pakai, ternyata beneran sesuai ekspektasi dan nggak ribet sama sekali.",
            f"Yang paling kerasa, kualitasnya kelihatan niat dan awet dipakai harian{(' buat ' + audience) if audience else ''}.",
            f"Kemarin pas lihat harganya sempet mikir ini beneran bagus apa nggak, eh ternyata malah di luar dugaan.",
            f"Kayaknya bakal kepake banget sih ini buat jangka panjang.",
        ]

    opener = story_openers.get(mood, story_openers.get("storytelling", list(story_openers.values())[0]))

    if mode == "organic":
        story_closer = "Kalian ada yang pernah ngalamin hal yang sama juga nggak? Cerita dong di bawah 👇"
    elif mode == "business":
        story_closer = f"Buat yang dari kemarin nanyain {name} ini, stoknya masih aman ya. Bisa langsung cek di sini 👇"
    else:
        story_closer = f"In this economy ga beli gapapa, bantu like & simpan utas ini ya teman2 ❤️\nBuat yang mau cek model & stoknya bisa langsung lihat di sini ya 👇"

    if thread_length <= 1:
        thread_posts = [f"{opener}\n\n{story_middles[0]}\n\n{story_closer}"]
    else:
        raw_posts = [opener]
        needed_middle = thread_length - 2
        for i in range(needed_middle):
            raw_posts.append(story_middles[i % len(story_middles)])
        raw_posts.append(story_closer)
        # Tambahkan penanda utas 1/3, 2/3, 3/3 persis screenshot Threads Indonesia
        thread_posts = [f"{p} ({idx + 1}/{thread_length})" for idx, p in enumerate(raw_posts)]

    threads = {"posts": thread_posts}

    facebook = {
        "post": (
            f"{hook}\n\n"
            f"Buat yang lagi cari solusi praktis, {name}{price_str} ini beneran ngebantu banget.{spec_str}\n\n"
            f"✔️ Kualitas mantap & awet\n"
            f"✔️ Harga ramah di kantong\n"
            f"✔️ Cocok dipakai harian\n\n"
            f"{fb_cta}\n\n"
            f"#rekomendasi #racunbelanja #spillproduk"
        )
    }

    short_name = name[:52]
    shopee_cap = f"Spill {short_name}! Cek keranjang oranye ✨ #racunshopee #shopeevideo #fyp"
    if len(shopee_cap) > 145:
        shopee_cap = shopee_cap[:142] + "..."

    return {
        "tiktok": tiktok,
        "threads": threads,
        "facebook": facebook,
        "shopee": {"caption": shopee_cap},
    }


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/sw.js")
def service_worker():
    # Diserve dari root ("/sw.js") bukan "/static/sw.js" supaya scope-nya
    # mencakup seluruh situs — syarat wajib browser untuk PWA installable.
    return send_from_directory(BASE_DIR / "static", "sw.js", mimetype="application/javascript")


@app.route("/healthz")
def healthz():
    # Dipakai hosting gratis (Render/Railway/dll) untuk cek apakah server hidup.
    return jsonify({"status": "ok"})


@app.route("/api/scrape", methods=["POST"])
def scrape_route():
    data = request.get_json(silent=True) or {}
    url = data.get("url", "").strip()
    if not url:
        return jsonify({"error": "URL tidak boleh kosong"}), 400
    info = extract_product_from_url(url)
    return jsonify(info)


@app.route("/api/generate", methods=["POST"])
def generate_route():
    data = request.get_json(silent=True) or {}
    product_name = data.get("product_name", "").strip()
    url = data.get("url", "").strip()

    # Jika nama produk kosong tapi URL ada, scrape dulu (sekalian ambil deskripsi & harga)
    scraped = None
    if url and not product_name:
        scraped = extract_product_from_url(url)
        data["product_name"] = scraped["title"]
        if scraped.get("description") and not data.get("product_description"):
            data["product_description"] = scraped["description"]
        if scraped.get("price") and not data.get("price"):
            data["price"] = scraped["price"]

    if not data.get("product_name"):
        return jsonify({"error": "Masukkan link produk atau nama/ide konten terlebih dahulu."}), 400

    prompt = build_prompt(data)
    provider = data.get("provider", "auto")  # auto | gemini | groq | local
    api_key = data.get("api_key", "").strip()
    env_gemini = os.environ.get("GEMINI_API_KEY", "").strip()
    env_groq = os.environ.get("GROQ_API_KEY", "").strip()

    result = None
    used_engine = "Smart Viral Formula (Gratis Offline)"

    if provider == "gemini":
        key = api_key or env_gemini
        if key:
            result = call_gemini_api(prompt, key)
            if result:
                used_engine = "Google Gemini Flash"
    elif provider == "groq":
        key = api_key or env_groq
        if key:
            result = call_groq_api(prompt, key)
            if result:
                used_engine = "Groq AI"
    elif provider == "auto":
        # Urutan otomatis: Gemini -> Groq -> Free AI Cloud -> Smart Viral Formula
        gemini_key = api_key if api_key.startswith(("AIza", "AQ.")) else env_gemini
        groq_key = api_key if api_key.startswith("gsk_") else env_groq

        if gemini_key:
            result = call_gemini_api(prompt, gemini_key)
            if result:
                used_engine = "Google Gemini Flash"

        if not result and groq_key:
            result = call_groq_api(prompt, groq_key)
            if result:
                used_engine = "Groq AI"

        if not result:
            result = call_pollinations_free(prompt)
            if result:
                used_engine = "Free AI Cloud Engine"

    if not result:
        result = generate_smart_fallback(data)
        used_engine = "Smart Viral Formula Engine (Gratis Tanpa Limit)"

    # Hapus URL karangan AI agar tidak ada link ganda / link palsu
    def _strip_other_urls(text: str, allowed_url: str = "") -> str:
        if not isinstance(text, str):
            return text
        cleaned = re.sub(
            r"https?://\S+",
            lambda m: m.group(0) if (allowed_url and m.group(0).rstrip(".,!?)") == allowed_url) else "",
            text,
        )
        cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()

    has_valid_url = bool(url and url.startswith("http"))
    target_url = url if has_valid_url else ""

    if isinstance(result.get("tiktok"), dict):
        for k in ("hook", "script", "cta", "caption"):
            if k in result["tiktok"]:
                result["tiktok"][k] = _strip_other_urls(result["tiktok"][k], target_url)
    if isinstance(result.get("facebook"), dict) and "post" in result["facebook"]:
        result["facebook"]["post"] = _strip_other_urls(result["facebook"]["post"], target_url)
    if isinstance(result.get("shopee"), dict) and "caption" in result["shopee"]:
        result["shopee"]["caption"] = _strip_other_urls(result["shopee"]["caption"], target_url)

    # Enforce batas Shopee <= 150 char
    if "shopee" in result and isinstance(result["shopee"], dict):
        cap = result["shopee"].get("caption", "")
        if len(cap) > 150:
            result["shopee"]["caption"] = cap[:147] + "..."

    # Auto-sisip link affiliate persis sesuai link input di akhir Reply terakhir Threads (hanya 1 link)
    threads_obj = result.get("threads")
    if isinstance(threads_obj, dict):
        posts = threads_obj.get("posts")
        if isinstance(posts, list) and len(posts) > 0:
            threads_obj["posts"] = [_strip_other_urls(p, "") for p in posts]
            if has_valid_url and data.get("mode", "affiliate") in ("affiliate", "business"):
                threads_obj["posts"][-1] = threads_obj["posts"][-1].rstrip() + f"\n\n{url}"

    return jsonify(
        {
            "status": "ok",
            "engine": used_engine,
            "product_name": data.get("product_name"),
            "scraped": scraped,
            "scripts": result,
        }
    )


@app.route("/api/bank", methods=["GET", "POST"])
def bank_route():
    webhook = os.environ.get("GSHEET_WEBHOOK_URL", "").strip()
    if not webhook:
        return jsonify({"storage": "local", "items": []})

    try:
        if request.method == "GET":
            resp = requests.get(webhook, timeout=15, allow_redirects=True)
        else:
            body = request.get_json(silent=True) or {}
            resp = requests.post(
                webhook,
                data=json.dumps(body),
                headers={"Content-Type": "text/plain;charset=utf-8"},
                timeout=20,
                allow_redirects=True,
            )

        content_type = resp.headers.get("content-type", "").lower()
        if "text/html" in content_type or resp.text.lstrip().startswith("<"):
            return jsonify(
                {
                    "storage": "gsheet",
                    "error": "Google Apps Script mengembalikan halaman HTML (kemungkinan akses Deploy belum diset ke 'Anyone' atau URL salah).",
                }
            ), 502

        payload = resp.json()
        if not payload.get("ok", True):
            return jsonify({"storage": "gsheet", "error": payload.get("error", "Error dari Google Sheet")}), 502

        if request.method == "GET":
            return jsonify({"storage": "gsheet", "items": payload.get("items", [])})
        return jsonify(
            {
                "storage": "gsheet",
                "added": payload.get("added", 0),
                "items": payload.get("items", []),
            }
        )
    except Exception as exc:
        return jsonify({"storage": "gsheet", "error": f"Gagal terhubung ke Google Sheet: {exc}"}), 502


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5055))
    print("\n" + "=" * 55)
    print("Captlis (Versi GRATIS) berjalan di:")
    print(f"http://127.0.0.1:{port}")
    print("=" * 55 + "\n")
    app.run(host="0.0.0.0", port=port, debug=False)
