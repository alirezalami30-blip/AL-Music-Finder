import json
import os
import shutil
import subprocess
import httpx
import gradio as gr

ACOUSTID_URL = "https://api.acoustid.org/v2/lookup"
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "18"))

def identify_audio(file_path):
    if not file_path:
        return "لطفاً یک فایل صوتی یا ویدیویی انتخاب کن."
    app_key = os.getenv("ACOUSTID_APP_KEY", "").strip()
    if not app_key:
        return "هنوز کلید AcoustID روی سرور تنظیم نشده است. پس از دریافت کلید، آن را در تنظیمات Space و بخش Variables and secrets با نام ACOUSTID_APP_KEY ثبت کن."
    if not shutil.which("fpcalc"):
        return "ابزار تشخیص اثر انگشت صوتی روی سرور نصب نشده است."
    try:
        if os.path.getsize(file_path) > MAX_UPLOAD_MB * 1024 * 1024:
            return f"حجم فایل باید کمتر از {MAX_UPLOAD_MB} مگابایت باشد."
        proc = subprocess.run(
            ["fpcalc", "-json", "-length", "120", file_path],
            capture_output=True, text=True, timeout=60, check=False
        )
        if proc.returncode != 0:
            return "صدای قابل‌خواندن در این فایل پیدا نشد. یک فایل صوتی یا ویدیویی دیگر امتحان کن."
        fp = json.loads(proc.stdout)
        duration = int(float(fp["duration"]))
        fingerprint = fp["fingerprint"]
        if duration < 5 or not fingerprint:
            return "فایل خیلی کوتاه است یا صدای قابل تشخیصی ندارد."
        response = httpx.post(
            ACOUSTID_URL,
            data={"duration": duration, "fingerprint": fingerprint,
                  "meta": "recordings+releasegroups+compress"},
            headers={"Acoustid-App-Key": app_key},
            timeout=30
        )
        if response.status_code == 429:
            return "سرویس تشخیص موقتاً شلوغ است؛ کمی بعد دوباره تلاش کن."
        response.raise_for_status()
        data = response.json()
        if data.get("status") != "ok":
            return "سرویس تشخیص موسیقی خطا برگرداند."
        matches = data.get("results", [])
        if not matches:
            return "متأسفانه آهنگی در پایگاه داده موجود پیدا نشد."
        best = max(matches, key=lambda x: float(x.get("score", 0)))
        recs = best.get("recordings", [])
        if not recs:
            return "اثر انگشت پیدا شد، اما نام آهنگ در اطلاعات موجود نبود."
        rec = recs[0]
        artist = ", ".join(a.get("name", "") for a in rec.get("artists", []) if a.get("name")) or "نامشخص"
        score = round(float(best.get("score", 0)) * 100)
        lines = [
            "### نتیجه تشخیص",
            f"**نام آهنگ:** {rec.get('title', 'نامشخص')}",
            f"**خواننده:** {artist}",
            f"**میزان تطابق:** {score}٪",
        ]
        if rec.get("id"):
            lines.append(f"[مشاهده اطلاعات آهنگ در MusicBrainz](https://musicbrainz.org/recording/{rec['id']})")
        lines.append("\nاین ابزار نام و اطلاعات آهنگ را پیدا می‌کند؛ فایل MP3 دارای حق نشر را دانلود یا ارسال نمی‌کند.")
        return "\n\n".join(lines)
    except subprocess.TimeoutExpired:
        return "پردازش فایل بیش از حد طول کشید؛ یک کلیپ کوتاه‌تر امتحان کن."
    except httpx.HTTPStatusError as e:
        return f"خطای سرویس تشخیص: HTTP {e.response.status_code}"
    except Exception as e:
        return f"خطای پردازش فایل: {type(e).__name__}"

with gr.Blocks(title="AL Music Finder", theme=gr.themes.Soft()) as demo:
    gr.Markdown("# 🎵 AL Music Finder\nیک فایل صوتی یا ویدیویی کوتاه بفرست تا نام آهنگ و خواننده را جست‌وجو کنم.")
    gr.Markdown(f"حداکثر حجم فایل: **{MAX_UPLOAD_MB} مگابایت** · پردازش فقط برای فایل‌هایی که اجازه استفاده از آن‌ها را داری.")
    upload = gr.File(label="انتخاب فایل صوتی یا ویدیویی", type="filepath",
                     file_types=["audio", "video"])
    button = gr.Button("تشخیص آهنگ", variant="primary")
    result = gr.Markdown()
    button.click(identify_audio, inputs=upload, outputs=result)
    gr.Markdown("این سرویس آهنگ را از روی اثر انگشت صوتی شناسایی می‌کند. نتیجه به موجود بودن آهنگ در پایگاه داده بستگی دارد؛ استفاده رایگان نامحدود تضمین‌شده نیست.")

demo.launch(server_name="0.0.0.0", server_port=int(os.getenv("PORT", "7860")))
