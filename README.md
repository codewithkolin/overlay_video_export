# Overlay Extraction Tool

A GUI application for extracting music overlay videos from audio files with customizable dimensions and alpha channel support.

## Features

- **GUI Interface**: User-friendly Tkinter-based interface
- **Batch Processing**: Process multiple audio files in a directory
- **Customizable Dimensions**: Set horizontal and vertical dimensions with auto-calculation
- **Alpha Channel Support**: Exports MOV files with ProRes 4444 encoding (Premiere Pro compatible)
- **Smart Skipping**: Automatically skips files that already have overlays
- **Progress Tracking**: Real-time progress bar and status log
- **High Quality Rendering**: Uses Playwright for HTML/CSS rendering (falls back to PIL if unavailable)

## Requirements

- Python 3.7 or higher
- FFmpeg (must be installed and available in system PATH)
- Required Python packages (see `requirements.txt`)

## Installation

1. **Install FFmpeg**:
   - **Windows**: Download from [https://ffmpeg.org/download.html](https://ffmpeg.org/download.html) and add to PATH
   - **macOS**: `brew install ffmpeg`
   - **Linux**: `sudo apt-get install ffmpeg`

2. **Install Python Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Install Playwright Browsers** (required for Playwright mode):
   ```bash
   playwright install chromium
   ```

## Files Included

- `extract_overlay_gui.py` - Main GUI application
- `audio_processor.py` - Audio file processing utilities
- `player_overlay_playwright.py` - Playwright-based overlay renderer (primary)
- `player_overlay.py` - PIL-based overlay renderer (fallback)
- `player_overlay.html` - HTML template for overlay rendering
- `player_overlay.css` - CSS styles for overlay rendering
- `requirements.txt` - Python package dependencies

## Usage

1. **Run the Application**:
   ```bash
   python extract_overlay_gui.py
   ```

2. **Select Input Directory**: Click "Select Input Directory" and choose the folder containing your audio files

3. **Scan for Audio Files**: Click "Scan Directory" to find all audio files (supports WAV, MP3, M4A, FLAC, AAC, OGG)

4. **Set Dimensions**: 
   - Enter horizontal (width) dimension in pixels
   - Vertical dimension is auto-calculated based on 9:2 aspect ratio
   - Uncheck auto-calculate to set both dimensions manually

5. **Extract Overlays**: Click "Extract Overlays" to start processing

## Configuration

### Output Directory

The output directory is hardcoded in `extract_overlay_gui.py`:
```python
BASE_OUTPUT_DIR = r"E:\4k edit\uploads\Overlay"
```

To change this, edit line 43 in `extract_overlay_gui.py`.

### Output Format

- **Container**: MOV
- **Codec**: ProRes 4444
- **Pixel Format**: yuva444p10le (10-bit YUV with alpha channel)
- **Frame Rate**: 30 fps
- **Alpha Channel**: Fully supported for transparent backgrounds

### Overlay Rendering Modes

1. **Playwright Mode** (default): Uses Chromium browser for HTML/CSS rendering
   - Higher quality text rendering
   - Better font support
   - Requires Playwright installation

2. **PIL Mode** (fallback): Uses Python Imaging Library
   - No browser dependencies
   - Faster rendering
   - Basic font support

The application automatically falls back to PIL if Playwright is unavailable.

## Supported Audio Formats

- WAV
- MP3
- M4A
- FLAC
- AAC
- OGG

## Output File Naming

- Output files are named: `{audio_filename}_overlay.mov`
- Folder structure from input directory is preserved in output directory
- If an overlay already exists, the file is automatically skipped
- Duplicate handling: If a file is created during processing, subsequent duplicates are numbered (e.g., `filename_overlay_1.mov`)

## Troubleshooting

### FFmpeg Not Found
- Ensure FFmpeg is installed and available in your system PATH
- Test by running `ffmpeg -version` in terminal/command prompt

### Playwright Installation Issues
- Run `playwright install chromium` to install browser binaries
- If issues persist, the application will automatically use PIL fallback mode

### Audio File Not Supported
- Ensure the audio file is in a supported format (WAV, MP3, M4A, FLAC, AAC, OGG)
- Check that pydub can read the file format (may require additional codecs)

### Output Directory Issues
- Ensure the output directory path exists or can be created
- Check write permissions for the output directory
- Update `BASE_OUTPUT_DIR` in `extract_overlay_gui.py` if needed

## Dependencies

- **tkinter**: GUI framework (included with Python)
- **pydub**: Audio file processing
- **Pillow (PIL)**: Image processing
- **playwright**: Browser automation for high-quality rendering
- **FFmpeg**: Video encoding (external dependency)

## Notes

- The application preserves folder structure from input to output directory
- Existing overlay files are automatically detected and skipped
- Progress is saved and displayed in real-time
- Processing can be cancelled at any time using the Cancel button

