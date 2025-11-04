import os
import io
import base64
import uuid
import json
from flask import Flask, render_template, request, url_for
from together import Together  # Import the client class
from gtts import gTTS
from PIL import Image

# --- Configuration and Initialization ---

app = Flask(__name__)

# --- Project Constants ---
# Set Together API key directly (⚠️ not recommended for production)
TOGETHER_API_KEY = "tgp_v1_1CNqrh5Ne89fBCTCLr5_BOTTn2dD3G46guPqsrJ85F8"

# Model ID - CHANGED to a known Llama Vision model for stability
MODEL_ID = "meta-llama/Llama-4-Scout-17B-16E-Instruct"
# Note: The original "meta-llama/Llama-3.3-70B-Instruct-Turbo-Free" might not fully support this API structure.
CACHE_FILE = "cache.json"

app.config['UPLOAD_FOLDER'] = 'static/uploads/'
app.config['AUDIO_FOLDER'] = 'static/audio/'
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg'}

# 1. FIX: Initialize the Together client object
client = Together(api_key=TOGETHER_API_KEY)

# Create directories and cache file if they don't exist
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['AUDIO_FOLDER'], exist_ok=True)
if not os.path.exists(CACHE_FILE):
    with open(CACHE_FILE, 'w') as f:
        json.dump({}, f)

# --- Caching Functions ---

def load_cache():
    """Loads the story cache from the JSON file."""
    try:
        with open(CACHE_FILE, 'r') as f:
            return json.load(f)
    except json.JSONDecodeError:
        return {}  # Return empty dictionary if file is corrupted

def save_cache(cache_data):
    """Saves the story cache to the JSON file."""
    with open(CACHE_FILE, 'w') as f:
        json.dump(cache_data, f, indent=4)

# --- Helper Functions ---

def allowed_file(filename):
    """Checks if the file extension is allowed."""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

def generate_story_with_llama(base64_image_data, image_hash):
    """Calls Together AI's Llama Vision model or retrieves from cache."""
    cache = load_cache()

    # 1. Check Cache
    if image_hash in cache:
        print("INFO: Story retrieved from cache.")
        return cache[image_hash]['story_text']
    
    # Check if client was initialized (though it is globally now)
    if not client:
        return "Error: Together AI client not initialized."

    # Prompt for a short, specific story
    prompt = "You are like a grandmother tell the simple short story to their children about the picture. Only return the story"

    try:
        # 2. FIX: Use the client object and the correct API method
        response = client.chat.completions.create(
            model=MODEL_ID,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                # Ensure correct MIME type for image data
                                "url": f"data:image/jpeg;base64,{base64_image_data}",
                            },
                        },
                    ],
                }
            ],
            max_tokens=300,
        )

        story_text = response.choices[0].message.content.strip()

        # 3. Save to Cache
        cache[image_hash] = {"story_text": story_text, "timestamp": os.path.getmtime(CACHE_FILE)}
        save_cache(cache)

        return story_text

    except Exception as e:
        return f"An error occurred with the Together AI API: {e}"

def generate_audio_gtts(text, audio_filename):
    """Converts text to speech using gTTS and returns the web URL."""
    tts = gTTS(text=text, lang='en')
    filepath = os.path.join(app.config['AUDIO_FOLDER'], audio_filename)
    tts.save(filepath)
    return url_for('static', filename=f'audio/{audio_filename}')


# --- Main Route (No changes needed here) ---

@app.route('/', methods=['GET', 'POST'])
def index():
    story_text = None
    audio_url = None
    image_url = None
    error = None

    if request.method == 'POST':
        file = request.files.get('file')

        if not file or file.filename == '' or not allowed_file(file.filename):
            error = 'Invalid or missing file.'
            return render_template('index.html', error=error)

        unique_id = str(uuid.uuid4())

        # 1. Image Preparation and Encoding
        try:
            img = Image.open(file.stream)

            file.stream.seek(0)
            image_hash = base64.b64encode(file.stream.read(32)).decode('utf-8')
            file.stream.seek(0)

            # Save image
            temp_img_filename = f'{unique_id}.{file.filename.rsplit(".", 1)[1].lower()}'
            img_path = os.path.join(app.config['UPLOAD_FOLDER'], temp_img_filename)
            img.save(img_path)
            image_url = url_for('static', filename=f'uploads/{temp_img_filename}')

            # Convert to Base64 (Crucially saving as JPEG bytes)
            buffered = io.BytesIO()
            img.convert('RGB').save(buffered, format="JPEG")
            img_str = base64.b64encode(buffered.getvalue()).decode("utf-8")

        except Exception as e:
            error = f"Error processing image: {e}"
            return render_template('index.html', error=error)

        # 2. Generate Story
        story_text = generate_story_with_llama(img_str, image_hash)

        if story_text.startswith("Error:"):
            error = story_text
        else:
            try:
                audio_filename = f'story_{unique_id}.mp3'
                audio_url = generate_audio_gtts(story_text, audio_filename)
            except Exception as e:
                error = f"Error generating audio: {e}"

    return render_template('index.html', story_text=story_text, audio_url=audio_url, image_url=image_url, error=error)


if __name__ == '__main__':
    # Add a safety check for the API key, even though it's hardcoded here
    if not TOGETHER_API_KEY:
        print("ERROR: TOGETHER_API_KEY is not set.")
    else:
        app.run(debug=True)