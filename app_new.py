import streamlit as st
import pandas as pd
import os
import asyncio
import edge_tts
import fitz  # PyMuPDF
from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips
import subprocess
import shutil

# --- PAGE CONFIG ---
st.set_page_config(
    page_title="L&D Video Studio",
    page_icon="🎬",
    layout="wide"
)

# --- CSS ---
st.markdown("""
<style>
    .block-container { padding-top: 2rem; padding-bottom: 2rem; }
    div.stButton > button:first-child { background-color: #FF4B4B; color: white; }
</style>
""", unsafe_allow_html=True)

# --- CONFIG ---
TEMP_DIR = "temp_processing"
OUTPUT_DIR = "generated_videos"

# Clean and recreate temp dirs on every reload to prevent clutter
if os.path.exists(TEMP_DIR): 
    try:
        shutil.rmtree(TEMP_DIR)
    except:
        pass
os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

VOICE_OPTIONS = {
    "🇮🇳 Neerja (Indian Female)": "en-IN-NeerjaNeural",
    "🇮🇳 Prabhat (Indian Male)": "en-IN-PrabhatNeural",
    "🇺🇸 Aria (US Female)": "en-US-AriaNeural",
    "🇺🇸 Christopher (US Male)": "en-US-ChristopherNeural",
    "🇬🇧 Sonia (UK Female)": "en-GB-SoniaNeural",
    "🇬🇧 Ryan (UK Male)": "en-GB-RyanNeural"
}

SPEED_OPTIONS = { "Slow 🐢": "-20%", "Normal 🐇": "+0%", "Fast 🐆": "+20%" }

# --- FUNCTIONS ---

def parse_excel_script(uploaded_excel):
    try:
        df = pd.read_excel(uploaded_excel)
        if 'Script' not in df.columns:
            st.error("❌ Excel must have a column named 'Script'.")
            return []
        return df['Script'].dropna().astype(str).tolist()
    except Exception as e:
        st.error(f"❌ Error reading Excel: {e}")
        return []

def save_uploaded_file(uploaded_file):
    file_path = os.path.join(TEMP_DIR, uploaded_file.name)
    with open(file_path, "wb") as f:
        f.write(uploaded_file.getbuffer())
    return file_path

def convert_pdf_to_images(pdf_path, output_folder):
    """Converts a PDF file into a list of image paths."""
    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        st.error(f"Error opening PDF: {e}")
        return []
        
    zoom_matrix = fitz.Matrix(2.0, 2.0)
    image_paths = []
    for i, page in enumerate(doc):
        pix = page.get_pixmap(matrix=zoom_matrix)
        img_name = f"slide_{i:03d}.png"
        img_path = os.path.join(output_folder, img_name)
        pix.save(img_path)
        image_paths.append(img_path)
    return image_paths

def convert_pptx_to_pdf_linux(pptx_path, output_folder):
    """
    Uses LibreOffice to convert PPTX to PDF on Linux.
    Returns the path to the generated PDF.
    """
    # LibreOffice command to convert to PDF
    cmd = [
        'libreoffice', '--headless', '--convert-to', 'pdf', 
        '--outdir', output_folder, 
        pptx_path
    ]
    
    # Run the subprocess
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        st.error("❌ LibreOffice not found. Please ensure 'packages.txt' includes 'libreoffice'.")
        return None
    except subprocess.CalledProcessError as e:
        st.error(f"❌ Conversion failed. File might be corrupt or LibreOffice is missing. Error: {e}")
        return None

    # The output file will have the same name but with .pdf extension
    base_name = os.path.basename(pptx_path)
    pdf_name = os.path.splitext(base_name)[0] + ".pdf"
    return os.path.join(output_folder, pdf_name)

async def generate_single_audio(text, voice, speed, output_path):
    communicate = edge_tts.Communicate(text, voice, rate=speed)
    await communicate.save(output_path)

def generate_video_pipeline(voice_name, voice_id, speed_rate, script_lines, image_paths, status_placeholder, progress_callback):
    safe_voice_name = voice_name.split()[1]
    safe_speed = speed_rate.replace('%', '').replace('+', '')
    run_id = f"{safe_voice_name}_{safe_speed}"
    voice_folder = os.path.join(TEMP_DIR, run_id)
    os.makedirs(voice_folder, exist_ok=True)

    audio_paths = []
    status_placeholder.write(f"🎙️ **{voice_name}**: Synthesizing audio...")
    
    async def run_audio_gen():
        tasks = []
        for idx, text in enumerate(script_lines):
            if idx >= len(image_paths): break
            audio_path = os.path.join(voice_folder, f"audio_{idx:03d}.mp3")
            audio_paths.append(audio_path)
            await generate_single_audio(text, voice_id, speed_rate, audio_path)
            progress_callback()
    asyncio.run(run_audio_gen())

    status_placeholder.write(f"🎬 **{voice_name}**: Rendering video...")
    clips = []
    for img, audio in zip(image_paths, audio_paths):
        try:
            audio_clip = AudioFileClip(audio)
            video_clip = ImageClip(img).set_duration(audio_clip.duration).set_audio(audio_clip)
            clips.append(video_clip)
        except Exception as e:
            st.warning(f"Skipping slide error: {e}")

    if not clips: return None

    final_filename = f"Video_{safe_voice_name}.mp4"
    final_path = os.path.join(OUTPUT_DIR, final_filename)
    # Using method="compose" ensures clips are sized correctly
    final_video = concatenate_videoclips(clips, method="compose")
    final_video.write_videofile(final_path, fps=24, codec="libx264", audio_codec="aac", logger=None)
    return final_path

# --- UI ---
st.title("🎬 L&D Automation Studio (Cloud)")
st.markdown("Upload **PDF or PPTX** Slides + **Excel Script** to generate videos.")

if 'generated_videos' not in st.session_state:
    st.session_state['generated_videos'] = []

left_col, right_col = st.columns([1, 1.5], gap="large")

with left_col:
    with st.container(border=True):
        st.subheader("📂 1. Upload Files")
        uploaded_slides = st.file_uploader("Upload Slides (PDF or PPTX)", type=["pdf", "pptx"])
        uploaded_excel = st.file_uploader("Upload Script (Excel)", type=["xlsx"])

    with st.container(border=True):
        st.subheader("🎛️ 2. Settings")
        selected_voices = st.multiselect("Select Narrators", list(VOICE_OPTIONS.keys()), default=["🇮🇳 Prabhat (Indian Male)"])
        selected_speed = st.select_slider("Speed", list(SPEED_OPTIONS.keys()), value="Normal 🐇")

with right_col:
    with st.container(border=True):
        st.subheader("🚀 3. Produce")
        if st.button("Generate Videos", type="primary", use_container_width=True):
            st.session_state['generated_videos'] = []
            if not uploaded_slides or not uploaded_excel:
                st.error("Upload both files first.")
            else:
                with st.status("Processing...", expanded=True) as status:
                    script_lines = parse_excel_script(uploaded_excel)
                    if script_lines:
                        # Handle Slides
                        status.write("🖼️ Processing Slides...")
                        slides_dir = os.path.join(TEMP_DIR, "slides")
                        os.makedirs(slides_dir, exist_ok=True)
                        
                        saved_slide_path = save_uploaded_file(uploaded_slides)
                        
                        # LOGIC: If PPTX, convert to PDF first using LibreOffice
                        if saved_slide_path.endswith(".pptx"):
                            status.write("⚙️ Converting PPTX to PDF (using LibreOffice)...")
                            converted_pdf = convert_pptx_to_pdf_linux(saved_slide_path, slides_dir)
                            if not converted_pdf:
                                st.stop()
                            # Now treat it like a normal PDF
                            image_paths = convert_pdf_to_images(converted_pdf, slides_dir)
                        else:
                            # It is already a PDF
                            image_paths = convert_pdf_to_images(saved_slide_path, slides_dir)
                        
                        # Verify slide count matches script
                        if len(image_paths) != len(script_lines):
                            st.warning(f"⚠️ Warning: {len(image_paths)} slides vs {len(script_lines)} script lines.")

                        # Generate
                        total_steps = len(script_lines) * len(selected_voices)
                        step_counter = [0]
                        def update_progress():
                            step_counter[0] += 1

                        for v_name in selected_voices:
                            v_id = VOICE_OPTIONS[v_name]
                            rate = SPEED_OPTIONS[selected_speed]
                            path = generate_video_pipeline(v_name, v_id, rate, script_lines, image_paths, status, update_progress)
                            if path: st.session_state['generated_videos'].append((v_name, path))
                        
                        status.update(label="Done!", state="complete")

    if st.session_state['generated_videos']:
        st.subheader("📥 Downloads")
        for v_name, path in st.session_state['generated_videos']:
            with open(path, "rb") as f:
                st.download_button(f"⬇️ {v_name}", f, file_name=os.path.basename(path))