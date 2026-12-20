import json
import os
import shutil
import subprocess

import gradio as gr
import httpx

ACOUSTID_URL = "https://api.acoustid.org/v2/lookup"
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "18"))


def identify_audio(file_path):
    if not file_path:
        return "لطفاً یک فایل صوتی یا ویدیویی انتخاب کن."

    app_key = os.getenv("ACOUSTID_APP_KEY", "").strip()
    if not app_key:
        return "کلید AcoustID روی سرور تنظیم نشده است. در تنظیمات سرویس، متغیر ACOUSTID_APP_KEY را ثبت کن."

    if not shutil.which("fpcalc"):
        return "ابزار fpcalc روی سرور نصب نشده است. تنظیمات Dockerfile را بررسی کن."

    try:
        if os.path.getsize(file_path) > MAX_UPLOAD_MB * 1024 * 1024:
            return f"حجم فایل باید حداکثر {MAX_UPLOAD_MB} مگابایت باشد."

        proc = subprocess.run(
            ["fpcalc", "-json", "-length", "120", file_path],
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        if proc.returncode != 0:
            return "صدای قابل‌خواندن در این فایل پیدا نشد. فایل صوتی یا ویدیویی دیگری امتحان کن."

        fp = json.loads(proc.stdout)
        duration = int(float(fp.get("duration", 0)))
        fingerprint = fp.get("fingerprint", "")
        if duration < 5 or not fingerprint:
            return "فایل خیلی کوتاه است یا صدای قابل تشخیصی ندارد."

        # AcoustID expects the API key as the 'client' form field, not an HTTP header.
        response = httpx.post(
            ACOUSTID_URL,
            data={
                "client": app_key,
                "duration": duration,
                "fingerprint": fingerprint,
                "meta": "recordings+releasegroups+compress",
            },
            timeout=30,
        )

        if response.status_code == 429:
            return "درخواست‌های سرویس موقتاً محدود شده‌اند؛ کمی بعد دوباره تلاش کن."
        response.raise_for_status()

        data = response.json()
        if data.get("status") != "ok":
            error = data.get("error", {})
            message = error.get("message", "خطای نامشخص")
            return f"خطای AcoustID: {message}"

        matches = data.get("results", [])
        if not matches:
            return "تطبیقی در پایگاه داده AcoustID پیدا نشد. یک بخش واضح‌تر از آهنگ امتحان کن."

        best = max(matches, key=lambda item: float(item.get("score", 0)))
        recordings = best.get("recordings", [])
        if not recordings:
            return "اثر انگشت صوتی پیدا شد، اما اطلاعات نام آهنگ در نتیجه موجود نبود."

        recording = recordings[0]
        artist = ", ".join(
            artist.get("name", "")
            for artist in recording.get("artists", [])
            if artist.get("name")
        ) or "نامشخص"
        score = round(float(best.get("score", 0)) * 100)

        lines = [
            "### نتیجه تشخیص",
            f"**نام آهنگ:** {recording.get('title', 'نامشخص')}",
            f"**خواننده:** {artist}",
            f"**میزان تطابق:** {score}٪",
        ]
        recording_id = recording.get("id")
        if recording_id:
            lines.append(
                f"[مشاهده اطلاعات آهنگ در MusicBrainz](https://musicbrainz.org/recording/{recording_id})"
            )
        lines.append(
            "این سرویس اطلاعات آهنگ را شناسایی می‌کند و فایل MP3 دارای حق نشر را دانلود یا ارسال نمی‌کند."
        )
        return "\n\n".join(lines)

    except subprocess.TimeoutExpired:
        return "پردازش فایل بیش از حد طول کشید؛ یک کلیپ کوتاه‌تر امتحان کن."
    except httpx.HTTPStatusError as exc:
        return f"خطای ارتباط با AcoustID: HTTP {exc.response.status_code}"
    except (ValueError, KeyError, json.JSONDecodeError):
        return "پاسخ سرویس یا اطلاعات فایل قابل‌خواندن نبود."
    except Exception as exc:
        return f"خطای پردازش فایل: {type(exc).__name__}"


with gr.Blocks(title="AL Music Finder", theme=gr.themes.Soft()) as demo:
    gr.Markdown(
        "# 🎵 AL Music Finder\n"
        "یک فایل صوتی یا ویدیویی بفرست تا نام آهنگ و خواننده را شناسایی کنم."
    )
    gr.Markdown(
        f"حداکثر حجم فایل: **{MAX_UPLOAD_MB} مگابایت**. "
        "فقط فایل‌هایی را بارگذاری کن که اجازه استفاده از آن‌ها را داری."
    )
    upload = gr.File(
        label="انتخاب فایل صوتی یا ویدیویی",
        type="filepath",
        file_types=["audio", "video"],
    )
    button = gr.Button("تشخیص آهنگ", variant="primary")
    result = gr.Markdown()
    button.click(identify_audio, inputs=upload, outputs=result)
    gr.Markdown(
        "دقت نتیجه به کیفیت صدا و موجود بودن آهنگ در پایگاه داده بستگی دارد. "
        "سهمیه و محدودیت‌های سرویس AcoustID ممکن است اعمال شود."
    )

if __name__ == "__main__":
    demo.launch(
        server_name="0.0.0.0",
        server_port=int(os.getenv("PORT", "3000")),
    )
