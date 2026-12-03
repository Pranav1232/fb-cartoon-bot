import os
import json
import time
import random
import asyncio
import urllib.parse
import requests
import edge_tts
from PIL import Image, ImageDraw
from google import genai
from moviepy.editor import (
    ImageClip, AudioFileClip, TextClip,
    CompositeVideoClip, concatenate_videoclips
)

# GitHub Secrets
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
FB_PAGE_ID = os.environ.get("FB_PAGE_ID")
FB_ACCESS_TOKEN = os.environ.get("FB_ACCESS_TOKEN")

client = genai.Client(api_key=GEMINI_API_KEY)
HISTORY_FILE = "used_topics.json"

NICHES = [
    "Funny relatable everyday life struggles in America",
    "Mind-blowing human psychology facts explained simply",
    "Weird historical facts that sound fake",
    "Smart life hacks nobody talks about",
    "Funny animal behaviors and secret thoughts"
]

def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r") as f:
            return json.load(f)
    return []

def save_history(history):
    with open(HISTORY_FILE, "w") as f:
        json.dump(history[-50:], f)

def generate_cartoon_script():
    history = load_history()
    niche = random.choice(NICHES)
    
    prompt = f"""
    You are a viral USA Facebook Reels creator making short 30-second animated cartoon videos.
    Niche: {niche}
    Avoid these previously used topics: {history[-15:]}

    Create a fresh, super engaging English cartoon video script with 4 scenes.
    Requirements:
    1. "topic": Short 3-5 word topic title.
    2. "hook": A 4-7 word viral top banner text (e.g. "99% of people don't know this...", "Why your brain lies to you").
    3. "caption": Engaging Facebook Reels caption with a question to boost comments + 5 trending USA hashtags.
    4. "scenes": List of 4 objects, each with:
       - "narration": 1-2 short, punchy American English sentences (total video ~25-35 seconds).
       - "image_prompt": Detailed prompt for a 2D colorful cartoon illustration (Pixar/modern flat cartoon style, expressive character, vibrant lighting, vertical 9:16 composition, NO text in image).

    Return strictly valid JSON:
    {{
      "topic": "...",
      "hook": "...",
      "caption": "...",
      "scenes": [
        {{"narration": "...", "image_prompt": "..."}}
      ]
    }}
    """
    
    for model_name in ["gemini-2.5-flash", "gemini-2.0-flash"]:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
            )
            raw = response.text.strip().replace("```json", "").replace("```", "").strip()
            return json.loads(raw)
        except Exception as e:
            print(f"Model {model_name} error: {e}")
            time.sleep(3)
    raise RuntimeError("Gemini script generation failed.")

def generate_image(prompt, index):
    filename = f"scene_{index}.jpg"
    full_prompt = f"2D animated cartoon style, vibrant colors, expressive characters, clean vector illustration, vertical portrait, {prompt}"
    encoded = urllib.parse.quote(full_prompt)
    seed = random.randint(1, 999999)
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=720&height=1280&seed={seed}&nologo=true"

    for attempt in range(3):
        try:
            r = requests.get(url, timeout=45)
            if r.status_code == 200 and len(r.content) > 5000:
                with open(filename, "wb") as f:
                    f.write(r.content)
                return filename
        except Exception as e:
            print(f"Image attempt {attempt+1} failed: {e}")
        time.sleep(3)

    # Fallback card agar Pollinations busy ho
    img = Image.new("RGB", (720, 1280), color=(30, 35, 60))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 250, 680, 1030], outline=(255, 200, 0), width=8)
    img.save(filename)
    return filename

async def generate_voice(text, filename):
    communicate = edge_tts.Communicate(text, "en-US-ChristopherNeural", rate="+8%")
    await communicate.save(filename)

def build_video(script_data, output_path="cartoon_reel.mp4"):
    scene_clips = []
    target_w, target_h = 720, 1280

    for i, scene in enumerate(script_data["scenes"]):
        img_path = generate_image(scene["image_prompt"], i)
        audio_path = f"voice_{i}.mp3"
        asyncio.run(generate_voice(scene["narration"], audio_path))

        audio = AudioFileClip(audio_path)
        duration = audio.duration + 0.2

        # Smooth Zoom-In Effect
        img_clip = (
            ImageClip(img_path)
            .resize((target_w, target_h))
            .set_duration(duration)
            .resize(lambda t: 1 + 0.04 * (t / duration))
            .set_position("center")
        )

        # Bottom Subtitles
        sub_clip = (
            TextClip(
                scene["narration"],
                fontsize=38,
                color="yellow",
                stroke_color="black",
                stroke_width=2,
                font="DejaVu-Sans-Bold",
                method="caption",
                size=(target_w - 80, None),
                align="center"
            )
            .set_position(("center", target_h - 280))
            .set_duration(duration)
        )

        comp = CompositeVideoClip([img_clip, sub_clip], size=(target_w, target_h)).set_audio(audio)
        scene_clips.append(comp)

    full_video = concatenate_videoclips(scene_clips, method="compose")

    # Top Viral Hook Banner
    hook_banner = (
        TextClip(
            f" {script_data['hook']} ",
            fontsize=44,
            color="white",
            bg_color="red",
            font="DejaVu-Sans-Bold",
            method="caption",
            size=(target_w - 60, None),
            align="center"
        )
        .set_position(("center", 90))
        .set_duration(full_video.duration)
    )

    final = CompositeVideoClip([full_video, hook_banner], size=(target_w, target_h))
    final.write_videofile(output_path, fps=24, codec="libx264", audio_codec="aac", logger=None)
    return output_path

def upload_facebook_reel(video_path, caption):
    init_url = f"https://graph.facebook.com/v21.0/{FB_PAGE_ID}/video_reels"
    init_res = requests.post(init_url, data={
        "upload_phase": "start",
        "access_token": FB_ACCESS_TOKEN
    }).json()

    if "video_id" not in init_res:
        print("Reel Init Error:", init_res)
        return init_res

    video_id = init_res["video_id"]
    upload_url = init_res["upload_url"]

    file_size = os.path.getsize(video_path)
    with open(video_path, "rb") as f:
        headers = {
            "Authorization": f"OAuth {FB_ACCESS_TOKEN}",
            "offset": "0",
            "file_size": str(file_size)
        }
        up_res = requests.post(upload_url, headers=headers, data=f).json()
        print("Upload Binary Status:", up_res)

    pub_res = requests.post(init_url, data={
        "upload_phase": "finish",
        "video_id": video_id,
        "video_state": "PUBLISHED",
        "description": caption,
        "access_token": FB_ACCESS_TOKEN
    }).json()
    return pub_res

if __name__ == "__main__":
    print("Generating AI Cartoon Script...")
    script = generate_cartoon_script()
    print(f"Topic: {script['topic']} | Hook: {script['hook']}")

    print("Rendering Cartoon Video...")
    video_file = build_video(script)

    print("Publishing to Facebook Reels...")
    result = upload_facebook_reel(video_file, script["caption"])
    print("Facebook Response:", result)

    if result.get("success") or "id" in result:
        history = load_history()
        history.append(script["topic"])
        save_history(history)
        print("Done! History saved.")
      
