#!/usr/bin/env python3
"""
GUI Version of Overlay Extraction Script
Extracts music overlay videos from audio files with customizable dimensions.
Auto-calculates vertical dimension based on horizontal input (maintains 9:2 ratio).
Text scales proportionally with resolution changes.
"""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import threading
import os
import sys
import math
import subprocess
import tempfile
import shutil
import re
from pydub import AudioSegment
from audio_processor import find_all_audio_files

# Try to import overlay modules
try:
    from player_overlay_playwright import create_player_overlay_frame, extract_song_title, close_browser
    use_playwright = True
except ImportError:
    try:
        from player_overlay import create_player_overlay_frame, extract_track_name
        use_playwright = False
    except ImportError:
        messagebox.showerror(
            "Import Error",
            "Could not import overlay modules.\n\n"
            "Please ensure player_overlay.py or player_overlay_playwright.py is in the same directory."
        )
        sys.exit(1)


# Recommended aspect ratio (9:2)
RECOMMENDED_RATIO = 9 / 2  # 4.5

# Hardcoded output directory
BASE_OUTPUT_DIR = r"E:\4k edit\uploads\Overlay"


def get_audio_duration(audio_path):
    """Get duration of audio file."""
    try:
        audio = AudioSegment.from_file(audio_path)
        return len(audio) / 1000.0  # Convert milliseconds to seconds
    except Exception as e:
        raise RuntimeError(f"Could not read audio file: {e}")


def get_audio_files_info(audio_files):
    """Get information about each audio file including duration."""
    files_info = []
    for audio_file in audio_files:
        duration = get_audio_duration(audio_file)
        files_info.append({
            'path': audio_file,
            'duration': duration
        })
    return files_info


def generate_single_track_overlay_frames(audio_file_info, fps=30, overlay_width=900, overlay_height=200, progress_callback=None):
    """
    Generate overlay frames for a single audio track at specified resolution.
    Text scales proportionally with resolution changes.
    """
    frames = []
    frame_duration = 1.0 / fps
    track_path = audio_file_info['path']
    track_duration = audio_file_info['duration']
    
    # Extract track name
    if use_playwright:
        song_title = extract_song_title(track_path)
    else:
        song_title = extract_track_name(track_path)
    
    # Calculate total number of frames needed for this track
    num_frames = math.ceil(track_duration * fps)
    
    # Fade duration constants (5 seconds)
    FADE_IN_DURATION = 5.0
    FADE_OUT_DURATION = 5.0
    fade_in_frames = math.ceil(FADE_IN_DURATION * fps)
    fade_out_frames = math.ceil(FADE_OUT_DURATION * fps)
    
    # Generate frames at FPS rate with fade in/out effects
    for frame_num in range(num_frames):
        # Call progress callback periodically during frame generation
        if progress_callback and frame_num % 30 == 0:  # Update every 30 frames (~1 second at 30fps)
            try:
                current_time = frame_num * frame_duration
                progress_callback(current_time, track_duration, f"Generating frames: {frame_num + 1}/{num_frames}")
            except:
                pass
        # Calculate current time within this track
        current_time = frame_num * frame_duration
        
        # For the last frame, ensure it shows the exact track duration
        if frame_num == num_frames - 1:
            current_time = track_duration
        else:
            current_time = min(current_time, track_duration)
        
        # Calculate opacity for fade in/out (no sliding)
        opacity = 1.0
        
        # Fade in at the start (opacity 0 to 1.0 over 5 seconds)
        if frame_num < fade_in_frames and fade_in_frames > 0:
            fade_progress = frame_num / fade_in_frames  # 0.0 to 1.0
            opacity = fade_progress  # Fade from transparent to opaque
        
        # Fade out at the end (opacity 1.0 to 0 over 5 seconds)
        elif frame_num >= num_frames - fade_out_frames and fade_out_frames > 0:
            frames_until_end = num_frames - frame_num
            fade_progress = frames_until_end / fade_out_frames  # 1.0 to 0.0
            opacity = fade_progress  # Fade from opaque to transparent
        
        # Generate frame at specified resolution with fade effects
        if use_playwright:
            # Playwright version supports opacity (no sliding)
            frame = create_player_overlay_frame(
                song_title, current_time, track_duration,
                width=overlay_width, height=overlay_height,
                opacity=opacity, slide_offset=0.0
            )
        else:
            # PIL version - apply opacity by adjusting alpha channel
            frame = create_player_overlay_frame(
                song_title, current_time, track_duration,
                width=overlay_width, height=overlay_height
            )
            # Apply opacity to the entire image
            if opacity < 1.0:
                from PIL import Image
                # Create alpha channel with opacity applied
                alpha = frame.split()[3]  # Get existing alpha channel
                alpha = alpha.point(lambda p: int(p * opacity))  # Multiply by opacity
                # Recombine RGB channels with modified alpha
                frame = Image.merge('RGBA', (*frame.split()[:3], alpha))
        
        # Ensure frame is exactly the right size
        if frame.size != (overlay_width, overlay_height):
            from PIL import Image
            frame = frame.resize((overlay_width, overlay_height), Image.Resampling.LANCZOS)
        
        frames.append((frame_num, frame))
    
    return frames


def export_overlay_video(audio_file_info, output_path, fps=30, overlay_width=900, overlay_height=200, progress_callback=None, log_callback=None):
    """
    Export a single overlay video with alpha channel.
    Uses ProRes 4444 for maximum Premiere Pro compatibility.
    """
    track_duration = audio_file_info['duration']
    
    # Log encoding method being used
    if log_callback:
        log_callback(f"  Using ProRes 4444 encoding (Premiere Pro compatible)")
        log_callback(f"  Pixel format: yuva444p10le (10-bit with alpha channel)")
    
    # Generate overlay frames at specified resolution
    # Extract progress callback for frame generation (if provided, it will be called during encoding too)
    frame_gen_callback = None
    if progress_callback:
        # Wrap the callback to provide frame generation updates
        def frame_gen_wrapper(current_time, total_duration, message):
            if progress_callback:
                try:
                    # Adjust message to indicate frame generation
                    if message and "Generating" in message:
                        progress_callback(current_time, total_duration, message)
                except:
                    pass
        frame_gen_callback = frame_gen_wrapper
    
    overlay_frames = generate_single_track_overlay_frames(
        audio_file_info, fps, overlay_width, overlay_height, progress_callback=frame_gen_callback
    )
    
    # Save frames to temporary directory
    temp_dir = tempfile.mkdtemp()
    
    if log_callback:
        log_callback(f"  Saving {len(overlay_frames)} frames to disk...")
    
    # Save frames as PNG images with sequential naming starting from 0
    for i, (frame_num, frame_img) in enumerate(overlay_frames):
        # Ensure frame is RGBA for alpha channel
        if frame_img.mode != 'RGBA':
            frame_img = frame_img.convert('RGBA')
        
        frame_path = os.path.join(temp_dir, f"frame_{i:06d}.png")
        frame_img.save(frame_path, 'PNG')
    
    if log_callback:
        log_callback(f"  ✓ Frames saved, preparing to encode with FFmpeg...")
    
    # Build FFmpeg command - Always use ProRes 4444 for Premiere Pro compatibility
    frame_pattern = os.path.join(temp_dir, "frame_%06d.png")
    
    # ProRes 4444 with alpha channel - best compatibility with Premiere Pro
    # Using sequential frame numbering starting from 0 ensures proper frame order
    ffmpeg_cmd = [
        'ffmpeg',
        '-framerate', str(fps),
        '-start_number', '0',  # Start frame numbering from 0
        '-i', frame_pattern,  # PNG sequence input
        '-c:v', 'prores_ks',  # ProRes codec
        '-profile:v', '4444',  # ProRes 4444 profile (supports alpha)
        '-pix_fmt', 'yuva444p10le',  # 10-bit YUV with alpha channel
        '-r', str(fps),  # Output frame rate
        '-y',  # Overwrite output file if exists
        output_path
    ]
    
    # Debug: Log the actual command being executed
    if log_callback:
        log_callback(f"  Starting FFmpeg ProRes encoding...")
    
    try:
        # Start FFmpeg process
        process = subprocess.Popen(
            ffmpeg_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            universal_newlines=True
        )
        
        # Parse progress from stderr
        current_time = 0.0
        progress_pattern = re.compile(r'time=(\d+):(\d+):(\d+\.\d+)')
        
        while True:
            output_line = process.stderr.readline()
            if not output_line and process.poll() is not None:
                break
            
            # Extract time from FFmpeg output line
            match = progress_pattern.search(output_line)
            if match:
                hours = int(match.group(1))
                minutes = int(match.group(2))
                seconds = float(match.group(3))
                current_time = hours * 3600 + minutes * 60 + seconds
                
                # Call progress callback if provided
                if progress_callback:
                    try:
                        progress_callback(current_time, track_duration)
                    except Exception:
                        pass  # Ignore callback errors
        
        # Wait for process to complete
        stdout, stderr = process.communicate()
        
        # Cleanup temp directory
        try:
            shutil.rmtree(temp_dir)
        except Exception:
            pass  # Ignore cleanup errors
        
        if process.returncode != 0:
            error_msg = stderr if stderr else stdout
            raise RuntimeError(f"FFmpeg error: {error_msg}")
        
        if os.path.exists(output_path):
            return output_path
        else:
            raise FileNotFoundError(f"Video file was not created: {output_path}")
            
    except FileNotFoundError:
        # Cleanup temp directory on error
        try:
            shutil.rmtree(temp_dir)
        except Exception:
            pass
        raise FileNotFoundError(
            "FFmpeg not found. Please install FFmpeg and ensure it's in your system PATH."
        )
    except Exception as e:
        # Cleanup temp directory on error
        try:
            shutil.rmtree(temp_dir)
        except Exception:
            pass
        raise RuntimeError(f"FFmpeg error: {str(e)}")


def check_ffmpeg_available():
    """Check if FFmpeg is installed and available in system PATH."""
    try:
        subprocess.run(
            ['ffmpeg', '-version'],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        return True
    except (FileNotFoundError, subprocess.CalledProcessError):
        return False


def check_gpu_encoding_available():
    """
    Check if GPU encoding is available (NVENC for NVIDIA GPUs).
    Returns tuple: (has_gpu, encoder_name, pixel_format)
    """
    try:
        # Check for NVIDIA NVENC encoders
        result = subprocess.run(
            ['ffmpeg', '-hide_banner', '-encoders'],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=True,
            timeout=5
        )
        
        encoders = result.stderr + result.stdout
        
        # Check for HEVC NVENC first (best quality, GPU-accelerated)
        if 'hevc_nvenc' in encoders:
            # HEVC NVENC doesn't support alpha, but we'll use it for speed
            return True, 'hevc_nvenc', 'yuv444p'
        
        # Fallback to H.264 NVENC (GPU-accelerated, faster)
        if 'h264_nvenc' in encoders:
            return True, 'h264_nvenc', 'yuv444p'
        
        # No GPU encoders found
        return False, None, None
    except Exception as e:
        # Log error for debugging
        print(f"GPU detection error: {e}")
        return False, None, None


def find_existing_overlays(directory):
    """
    Find all existing overlay files in directory and all subdirectories.
    Returns a set of normalized base names (without _overlay.mov suffix).
    """
    overlay_files = set()
    
    for root, dirs, files in os.walk(directory):
        for file in files:
            if file.endswith('_overlay.mov') or '_overlay_' in file:
                # Extract the base name before _overlay
                # Handle patterns like: name_overlay.mov or name_overlay_1.mov
                base_name = file
                if '_overlay.mov' in file:
                    base_name = file.replace('_overlay.mov', '')
                elif '_overlay_' in file:
                    # Extract everything before _overlay_
                    parts = file.split('_overlay_')
                    base_name = parts[0]
                
                # Normalize: lowercase and remove spaces for matching
                normalized = base_name.lower().strip()
                overlay_files.add(normalized)
    
    return overlay_files


def get_output_path_for_audio(audio_path, base_input_dir):
    """
    Calculate the output path for an overlay file based on the audio file path.
    Preserves folder structure relative to base_input_dir.
    Returns: (output_directory, output_filename)
    """
    # Get relative path from base input directory
    try:
        rel_path = os.path.relpath(audio_path, base_input_dir)
    except ValueError:
        # If audio_path is not under base_input_dir, use just the filename
        rel_path = os.path.basename(audio_path)
    
    # Get directory and filename
    rel_dir = os.path.dirname(rel_path)
    audio_basename = os.path.basename(rel_path)
    
    # Create output directory (preserving structure)
    if rel_dir:
        output_dir = os.path.join(BASE_OUTPUT_DIR, rel_dir)
    else:
        output_dir = BASE_OUTPUT_DIR
    
    # Get audio filename without extension
    audio_name_without_ext = os.path.splitext(audio_basename)[0]
    
    # Clean the name for filename
    safe_name = "".join(c for c in audio_name_without_ext if c.isalnum() or c in (' ', '-', '_')).strip()
    safe_name = safe_name.replace(' ', '_')
    
    if not safe_name:
        # Fallback to original name if cleaning results in empty
        safe_name = audio_name_without_ext or "track"
    
    # Create output filename
    output_filename = f"{safe_name}_overlay.mov"
    
    return output_dir, output_filename


def has_existing_overlay(audio_path, existing_overlays, output_directory):
    """
    Check if an overlay file already exists for the given audio file.
    Compares normalized base names.
    """
    # Get base name of audio file (without extension)
    audio_basename = os.path.basename(audio_path)
    audio_name_without_ext = os.path.splitext(audio_basename)[0]
    
    # Clean the name (same logic as in process_extraction)
    safe_name = "".join(c for c in audio_name_without_ext if c.isalnum() or c in (' ', '-', '_')).strip()
    safe_name = safe_name.replace(' ', '_')
    
    if not safe_name:
        return False
    
    # Normalize for comparison
    normalized = safe_name.lower().strip()
    
    # Check if this normalized name exists in the overlay set
    return normalized in existing_overlays


class OverlayExtractorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Overlay Extraction Tool")
        self.root.geometry("900x850")
        self.root.resizable(True, True)
        
        # Variables
        self.audio_files = []
        self.base_input_dir = None  # User-selected input directory
        self.base_output_dir = BASE_OUTPUT_DIR
        self.horizontal_var = tk.StringVar(value="900")
        self.vertical_var = tk.StringVar(value="200")
        self.auto_calculate = tk.BooleanVar(value=True)
        
        # Cancel handling
        self.cancel_requested = False
        self.processing_thread = None
        
        # Check FFmpeg availability
        if not check_ffmpeg_available():
            messagebox.showerror(
                "FFmpeg Not Found",
                "FFmpeg is not installed or not in your system PATH.\n\n"
                "Please install FFmpeg:\n"
                "  macOS: brew install ffmpeg\n"
                "  Windows: Download from https://ffmpeg.org/download.html\n"
                "  Linux: sudo apt-get install ffmpeg\n\n"
                "The application will close."
            )
            root.quit()
            return
        
        self.create_widgets()
        
        # Bind horizontal entry to auto-calculate vertical
        self.horizontal_entry.bind('<KeyRelease>', self.on_horizontal_change)
    
    def create_widgets(self):
        # Title
        title_label = tk.Label(
            self.root,
            text="Overlay Extraction Tool",
            font=("Arial", 18, "bold")
        )
        title_label.pack(pady=10)
        
        subtitle_label = tk.Label(
            self.root,
            text="Extract music overlay videos with alpha channel",
            font=("Arial", 10),
            fg="gray"
        )
        subtitle_label.pack(pady=(0, 10))
        
        # Directory selection
        dir_frame = tk.Frame(self.root)
        dir_frame.pack(pady=5, padx=20, fill="x")
        
        tk.Label(dir_frame, text="Directories:", font=("Arial", 11, "bold")).pack(anchor="w")
        
        # Output directory info (hardcoded)
        dir_info_label = tk.Label(
            dir_frame,
            text=f"Output: {BASE_OUTPUT_DIR}",
            font=("Arial", 9),
            fg="gray",
            anchor="w",
            wraplength=600,
            justify="left"
        )
        dir_info_label.pack(anchor="w", pady=(3, 3))
        
        # Input directory selection
        input_dir_frame = tk.Frame(dir_frame)
        input_dir_frame.pack(fill="x", pady=3)
        
        tk.Label(input_dir_frame, text="Input Directory:", font=("Arial", 10), width=15, anchor="w").pack(side="left")
        
        self.input_dir_label = tk.Label(
            input_dir_frame,
            text="Not selected",
            fg="gray",
            anchor="w",
            wraplength=400
        )
        self.input_dir_label.pack(side="left", fill="x", expand=True, padx=(10, 10))
        
        tk.Button(
            input_dir_frame,
            text="Select Input Directory",
            command=self.select_input_directory
        ).pack(side="right")
        
        # Scan button
        dir_btn_frame = tk.Frame(dir_frame)
        dir_btn_frame.pack(fill="x", pady=3)
        
        self.dir_label = tk.Label(
            dir_btn_frame,
            text="Click 'Scan Directory' to find audio files",
            fg="gray",
            anchor="w",
            wraplength=400
        )
        self.dir_label.pack(side="left", fill="x", expand=True)
        
        tk.Button(
            dir_btn_frame,
            text="Scan Directory",
            command=self.select_directory
        ).pack(side="right", padx=(10, 0))
        
        # Audio files found
        audio_info_frame = tk.Frame(self.root)
        audio_info_frame.pack(pady=3, padx=20, fill="x")
        
        self.audio_label = tk.Label(
            audio_info_frame,
            text="No audio files found",
            fg="gray",
            anchor="w",
            wraplength=600,
            font=("Arial", 10)
        )
        self.audio_label.pack(anchor="w")
        
        # Dimensions section
        dims_frame = tk.Frame(self.root)
        dims_frame.pack(pady=5, padx=20, fill="x")
        
        tk.Label(dims_frame, text="Overlay Dimensions:", font=("Arial", 11, "bold")).pack(anchor="w")
        
        # Auto-calculate checkbox
        auto_frame = tk.Frame(dims_frame)
        auto_frame.pack(fill="x", pady=(3, 3))
        
        tk.Checkbutton(
            auto_frame,
            text="Auto-calculate vertical based on aspect ratio (9:2)",
            variable=self.auto_calculate,
            command=self.toggle_auto_calculate,
            font=("Arial", 10)
        ).pack(anchor="w")
        
        # Horizontal dimension
        horizontal_frame = tk.Frame(dims_frame)
        horizontal_frame.pack(fill="x", pady=3)
        
        tk.Label(horizontal_frame, text="Horizontal (width):", font=("Arial", 10), width=18, anchor="w").pack(side="left")
        self.horizontal_entry = tk.Entry(
            horizontal_frame,
            textvariable=self.horizontal_var,
            font=("Arial", 11),
            width=15
        )
        self.horizontal_entry.pack(side="left", padx=(10, 0))
        tk.Label(horizontal_frame, text="pixels", font=("Arial", 10), fg="gray").pack(side="left", padx=(5, 0))
        
        # Vertical dimension
        vertical_frame = tk.Frame(dims_frame)
        vertical_frame.pack(fill="x", pady=3)
        
        tk.Label(vertical_frame, text="Vertical (height):", font=("Arial", 10), width=18, anchor="w").pack(side="left")
        self.vertical_entry = tk.Entry(
            vertical_frame,
            textvariable=self.vertical_var,
            font=("Arial", 11),
            width=15,
            state="readonly" if self.auto_calculate.get() else "normal"
        )
        self.vertical_entry.pack(side="left", padx=(10, 0))
        tk.Label(vertical_frame, text="pixels", font=("Arial", 10), fg="gray").pack(side="left", padx=(5, 0))
        
        # Aspect ratio info
        self.ratio_label = tk.Label(
            dims_frame,
            text="Aspect ratio: 4.500 (recommended: 4.500)",
            font=("Arial", 9),
            fg="green"
        )
        self.ratio_label.pack(anchor="w", pady=(3, 0))
        
        
        # Progress section
        progress_frame = tk.Frame(self.root)
        progress_frame.pack(pady=5, padx=20, fill="x")
        
        self.progress_var = tk.StringVar(value="Ready to extract overlays")
        self.progress_label = tk.Label(
            progress_frame,
            textvariable=self.progress_var,
            font=("Arial", 10)
        )
        self.progress_label.pack()
        
        self.progress_bar = ttk.Progressbar(
            progress_frame,
            mode='determinate',
            length=400,
            maximum=100
        )
        self.progress_bar.pack(pady=5)
        
        self.progress_percent_var = tk.StringVar(value="0%")
        self.progress_percent_label = tk.Label(
            progress_frame,
            textvariable=self.progress_percent_var,
            font=("Arial", 14, "bold"),
            fg="blue"
        )
        self.progress_percent_label.pack()
        
        # Status text
        status_frame = tk.Frame(self.root)
        status_frame.pack(pady=5, padx=20, fill="both", expand=True)
        
        tk.Label(status_frame, text="Status Log:", font=("Arial", 10, "bold")).pack(anchor="w", pady=(0, 3))
        
        # Create frame for text widget with scrollbar
        text_frame = tk.Frame(status_frame)
        text_frame.pack(fill="both", expand=True)
        
        # Add scrollbar
        scrollbar = tk.Scrollbar(text_frame)
        scrollbar.pack(side="right", fill="y")
        
        self.status_text = tk.Text(
            text_frame,
            height=10,  # Increased from 4 to 10
            width=70,
            wrap=tk.WORD,
            state="disabled",
            font=("Courier", 9),
            yscrollcommand=scrollbar.set
        )
        self.status_text.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.status_text.yview)
        
        # Button frame - placed after status text, always visible
        button_frame = tk.Frame(self.root)
        button_frame.pack(pady=10, padx=20, fill="x")
        
        # Extract button
        self.extract_btn = tk.Button(
            button_frame,
            text="Extract Overlays",
            command=self.extract_overlays,
            font=("Arial", 12, "bold"),
            bg="#4CAF50",
            fg="white",
            height=2,
            state="disabled"
        )
        self.extract_btn.pack(side="left", padx=5, expand=True, fill="x")
        
        # Cancel button
        self.cancel_btn = tk.Button(
            button_frame,
            text="Cancel",
            command=self.cancel_extraction,
            font=("Arial", 12, "bold"),
            bg="#ff9800",
            fg="white",
            height=2,
            state="disabled"
        )
        self.cancel_btn.pack(side="left", padx=5, expand=True, fill="x")
        
        # Reset button
        self.reset_btn = tk.Button(
            button_frame,
            text="Reset",
            command=self.reset_all,
            font=("Arial", 12, "bold"),
            bg="#f44336",
            fg="white",
            height=2
        )
        self.reset_btn.pack(side="left", padx=5, expand=True, fill="x")
        
        # Update initial state
        self.update_extract_button_state()
        self.on_horizontal_change()
    
    def on_horizontal_change(self, event=None):
        """Auto-calculate vertical dimension when horizontal changes."""
        if self.auto_calculate.get():
            try:
                horizontal = int(self.horizontal_var.get())
                if horizontal > 0:
                    vertical = round(horizontal / RECOMMENDED_RATIO)
                    # Ensure even number for video encoding compatibility
                    if vertical % 2 != 0:
                        vertical += 1
                    self.vertical_var.set(str(vertical))
                    self.update_aspect_ratio_info()
            except ValueError:
                pass
    
    def toggle_auto_calculate(self):
        """Toggle auto-calculation mode."""
        if self.auto_calculate.get():
            self.vertical_entry.config(state="readonly")
            self.on_horizontal_change()
        else:
            self.vertical_entry.config(state="normal")
            self.vertical_entry.bind('<KeyRelease>', self.update_aspect_ratio_info)
    
    def update_aspect_ratio_info(self, event=None):
        """Update aspect ratio information label."""
        try:
            horizontal = int(self.horizontal_var.get())
            vertical = int(self.vertical_var.get())
            if horizontal > 0 and vertical > 0:
                ratio = horizontal / vertical
                diff = abs(ratio - RECOMMENDED_RATIO)
                if diff < 0.01:
                    self.ratio_label.config(
                        text=f"Aspect ratio: {ratio:.3f} (recommended: {RECOMMENDED_RATIO:.3f}) ✓",
                        fg="green"
                    )
                elif diff < 0.1:
                    self.ratio_label.config(
                        text=f"Aspect ratio: {ratio:.3f} (recommended: {RECOMMENDED_RATIO:.3f}) - Close",
                        fg="orange"
                    )
                else:
                    self.ratio_label.config(
                        text=f"Aspect ratio: {ratio:.3f} (recommended: {RECOMMENDED_RATIO:.3f}) ⚠ Warning",
                        fg="red"
                    )
        except ValueError:
            self.ratio_label.config(text="Invalid dimensions", fg="red")
    
    def select_input_directory(self):
        """Select input directory containing audio files."""
        directory = filedialog.askdirectory(title="Select Input Directory with Audio Files")
        
        if directory:
            self.base_input_dir = directory
            self.input_dir_label.config(text=directory, fg="black")
            self.log_status(f"Input directory selected: {directory}")
            self.update_extract_button_state()
    
    def select_directory(self):
        """Scan selected input directory for audio files."""
        # Check if input directory is selected
        if not self.base_input_dir:
            messagebox.showwarning(
                "No Input Directory",
                "Please select an input directory first."
            )
            return
        
        directory = self.base_input_dir
        
        # Check if directory exists
        if not os.path.exists(directory):
            messagebox.showerror(
                "Directory Not Found",
                f"Input directory does not exist:\n{directory}\n\nPlease select a valid directory."
            )
            return
        
        self.dir_label.config(text=f"Scanning: {directory}", fg="black")
        
        # Find all audio files in the directory
        self.log_status(f"Scanning directory: {directory}")
        self.log_status("Looking for audio files...")
        self.root.update()
        
        try:
            audio_files = find_all_audio_files(directory)
            
            # Check for existing overlays in output directory and subdirectories
            self.log_status(f"Checking for existing overlay files in: {self.base_output_dir}")
            self.root.update()
            existing_overlays = find_existing_overlays(self.base_output_dir)
            
            # Filter out audio files that already have overlays
            files_to_process = []
            skipped_files = []
            
            for audio_file in audio_files:
                if has_existing_overlay(audio_file, existing_overlays, self.base_output_dir):
                    skipped_files.append(audio_file)
                else:
                    files_to_process.append(audio_file)
            
            if len(skipped_files) > 0:
                self.log_status(f"Skipping {len(skipped_files)} file(s) with existing overlays")
            
            if len(files_to_process) > 0:
                self.audio_files = files_to_process
                file_count = len(self.audio_files)
                skipped_count = len(skipped_files)
                
                file_text = f"Found {file_count} audio file{'s' if file_count != 1 else ''} to process"
                if skipped_count > 0:
                    file_text += f" ({skipped_count} skipped - overlay exists)"
                
                # Show first few filenames
                if file_count <= 5:
                    file_text += f":\n  {', '.join([os.path.basename(f) for f in self.audio_files])}"
                else:
                    file_text += f":\n  {', '.join([os.path.basename(f) for f in self.audio_files[:5]])} ... and {file_count - 5} more"
                
                self.audio_label.config(text=file_text, fg="green")
                self.log_status(f"Found {file_count} audio file(s) to process (skipped {skipped_count} with existing overlays)")
            elif len(skipped_files) > 0:
                self.audio_files = []
                self.audio_label.config(
                    text=f"All {len(skipped_files)} audio file(s) already have overlays",
                    fg="orange"
                )
                self.log_status(f"All {len(skipped_files)} audio file(s) already have overlays")
                messagebox.showinfo(
                    "All Files Skipped",
                    f"All {len(skipped_files)} audio file(s) already have overlay files.\n\n"
                    "No new overlays need to be created."
                )
            else:
                self.audio_files = []
                self.audio_label.config(text="No audio files found in this directory", fg="red")
                self.log_status("No audio files found in directory")
                messagebox.showwarning(
                    "No Audio Files",
                    "No audio files found in the selected directory.\n\n"
                    "Supported formats: WAV, MP3, M4A, FLAC, AAC, OGG"
                )
            
            self.update_extract_button_state()
        except Exception as e:
            self.audio_files = []
            self.audio_label.config(text=f"Error scanning directory: {str(e)}", fg="red")
            messagebox.showerror("Error", f"Error scanning directory:\n\n{str(e)}")
    
    def update_extract_button_state(self):
        """Update extract button state based on inputs."""
        if len(self.audio_files) > 0:
            try:
                horizontal = int(self.horizontal_var.get())
                vertical = int(self.vertical_var.get())
                if horizontal > 0 and vertical > 0:
                    self.extract_btn.config(state="normal")
                    return
            except ValueError:
                pass
        self.extract_btn.config(state="disabled")
    
    def cancel_extraction(self):
        """Cancel the ongoing extraction process."""
        if self.processing_thread and self.processing_thread.is_alive():
            self.cancel_requested = True
            self.log_status("\n⚠ Cancellation requested... Please wait...")
            self.cancel_btn.config(state="disabled")
    
    def reset_all(self):
        """Reset all inputs."""
        self.audio_files = []
        self.base_input_dir = None
        self.horizontal_var.set("900")
        self.vertical_var.set("200")
        self.auto_calculate.set(True)
        self.vertical_entry.config(state="readonly")
        self.cancel_requested = False
        
        self.input_dir_label.config(text="Not selected", fg="gray")
        self.dir_label.config(text="Click 'Scan Directory' to find audio files", fg="gray")
        self.audio_label.config(text="No audio files found", fg="gray")
        self.progress_var.set("Ready to extract overlays")
        self.progress_bar['value'] = 0
        self.progress_percent_var.set("0%")
        
        self.status_text.config(state="normal")
        self.status_text.delete(1.0, tk.END)
        self.status_text.config(state="disabled")
        
        self.extract_btn.config(state="disabled")
        self.cancel_btn.config(state="disabled")
        self.on_horizontal_change()
    
    def log_status(self, message):
        """Thread-safe logging to status text."""
        def update():
            self.status_text.config(state="normal")
            self.status_text.insert(tk.END, message + "\n")
            self.status_text.see(tk.END)
            self.status_text.config(state="disabled")
        self.root.after(0, update)
    
    def update_progress(self, value, message="", percent=None):
        """Thread-safe progress bar update."""
        def update():
            self.progress_bar['value'] = value
            if message:
                self.progress_var.set(message)
            percent_value = percent if percent is not None else int(value)
            self.progress_percent_var.set(f"{percent_value}%")
        self.root.after(0, update)
    
    def extract_overlays(self):
        """Start overlay extraction process."""
        if len(self.audio_files) == 0:
            messagebox.showwarning("No Audio Files", "Please scan for audio files first.")
            return
        
        # Check if input directory is selected
        if not self.base_input_dir:
            messagebox.showwarning("No Input Directory", "Please select an input directory first.")
            return
        
        # Verify base directories exist
        if not os.path.exists(self.base_input_dir):
            messagebox.showerror("Directory Not Found", f"Input directory does not exist:\n{self.base_input_dir}")
            return
        
        try:
            overlay_width = int(self.horizontal_var.get())
            overlay_height = int(self.vertical_var.get())
            
            if overlay_width <= 0 or overlay_height <= 0:
                raise ValueError("Dimensions must be positive")
        except ValueError:
            messagebox.showerror("Invalid Dimensions", "Please enter valid dimensions.")
            return
        
        # Disable button during processing
        self.extract_btn.config(state="disabled")
        self.cancel_btn.config(state="normal")
        self.cancel_requested = False
        self.progress_bar['value'] = 0
        self.progress_var.set("Starting extraction...")
        self.progress_percent_var.set("0%")
        self.status_text.config(state="normal")
        self.status_text.delete(1.0, tk.END)
        self.status_text.config(state="disabled")
        self.log_status(f"Starting extraction for {len(self.audio_files)} file(s)...")
        self.log_status(f"Input directory: {self.base_input_dir}")
        self.log_status(f"Output directory: {self.base_output_dir}")
        self.log_status(f"Resolution: {overlay_width}x{overlay_height}")
        self.log_status("=" * 60)
        
        # Run in separate thread
        self.processing_thread = threading.Thread(
            target=self.process_extraction,
            args=(overlay_width, overlay_height)
        )
        self.processing_thread.daemon = True
        self.processing_thread.start()
    
    def process_extraction(self, overlay_width, overlay_height):
        """Process overlay extraction in background thread."""
        try:
            self.log_status("Starting overlay extraction process...")
            self.update_progress(0, "Initializing...")
            
            # Using ProRes 4444 for Premiere Pro compatibility
            self.log_status("Using ProRes 4444 encoding (Premiere Pro compatible)")
            
            # Get audio files info
            self.log_status(f"Reading {len(self.audio_files)} audio file(s)...")
            audio_files_info = get_audio_files_info(self.audio_files)
            total_files = len(audio_files_info)
            
            self.log_status(f"Extracting {total_files} overlay video(s) at {overlay_width}x{overlay_height}...")
            
            # Close any existing browser before processing
            if use_playwright:
                try:
                    close_browser()
                except:
                    pass
            
            # Track processing stats
            processed_count = 0
            skipped_count = 0
            error_count = 0
            
            # Process each audio file
            for i, audio_info in enumerate(audio_files_info):
                # Check for cancellation
                if self.cancel_requested:
                    self.log_status("\n⚠ Processing cancelled by user")
                    self.update_progress(0, "Cancelled")
                    def on_cancel():
                        self.extract_btn.config(state="normal")
                        self.cancel_btn.config(state="disabled")
                        messagebox.showinfo("Cancelled", "Extraction cancelled by user.")
                    self.root.after(0, on_cancel)
                    return
                
                track_path = audio_info['path']
                track_duration = audio_info['duration']
                
                # Calculate output path preserving folder structure
                output_dir, output_filename = get_output_path_for_audio(track_path, self.base_input_dir)
                base_output_path = os.path.join(output_dir, output_filename)
                
                # Check if this file was marked to skip (from previous recheck)
                if audio_info.get('_skip', False):
                    skipped_count += 1
                    self.log_status(f"\n[{i+1}/{total_files}] Skipping: {os.path.basename(track_path)} (overlay exists - detected during processing)")
                    # Adjust progress to account for skipped file
                    file_progress = ((i + 1) / total_files) * 100
                    self.update_progress(
                        file_progress,
                        f"Skipped {i+1}/{total_files}: {os.path.basename(track_path)} (overlay exists)",
                        int(file_progress)
                    )
                    continue
                
                # Check if overlay already exists at the base path (before processing)
                if os.path.exists(base_output_path):
                    skipped_count += 1
                    self.log_status(f"\n[{i+1}/{total_files}] Skipping: {os.path.basename(track_path)} (overlay exists)")
                    # Adjust progress to account for skipped file
                    file_progress = ((i + 1) / total_files) * 100
                    self.update_progress(
                        file_progress,
                        f"Skipped {i+1}/{total_files}: {os.path.basename(track_path)} (overlay exists)",
                        int(file_progress)
                    )
                    continue
                
                # Handle duplicates in same directory (if file was created between check and now)
                output_path = base_output_path
                counter = 1
                while os.path.exists(output_path):
                    base_name = os.path.splitext(output_filename)[0]
                    output_filename = f"{base_name}_{counter}.mov"
                    output_path = os.path.join(output_dir, output_filename)
                    counter += 1
                
                # Create output directory if it doesn't exist
                os.makedirs(output_dir, exist_ok=True)
                
                # Extract track name for display
                if use_playwright:
                    track_name = extract_song_title(track_path)
                else:
                    track_name = extract_track_name(track_path)
                
                # Clean track name for display
                safe_track_name = "".join(c for c in track_name if c.isalnum() or c in (' ', '-', '_')).strip()
                safe_track_name = safe_track_name.replace(' ', '_')
                
                if not safe_track_name:
                    safe_track_name = f"track_{i+1}"
                
                # Update progress - update UI immediately
                file_progress = (i / total_files) * 100
                
                # Clear and prominent logging for which overlay is being created
                self.log_status(f"\n{'=' * 70}")
                self.log_status(f"CREATING OVERLAY [{i+1}/{total_files}]")
                self.log_status(f"{'=' * 70}")
                self.log_status(f"  Input File: {os.path.basename(track_path)}")
                self.log_status(f"  Track Name: {track_name}")
                self.log_status(f"  Duration: {track_duration:.2f} seconds ({track_duration/60:.2f} minutes)")
                self.log_status(f"  Output File: {os.path.relpath(output_path, self.base_output_dir)}")
                self.log_status(f"  Output Path: {output_path}")
                self.log_status(f"  Resolution: {overlay_width}x{overlay_height}")
                
                self.update_progress(
                    file_progress,
                    f"Creating overlay {i+1}/{total_files}: {track_name[:50]}...",
                    int(file_progress)
                )
                self.root.update()  # Force UI update
                
                # Initialize browser if needed
                if use_playwright:
                    try:
                        from player_overlay_playwright import get_browser
                        get_browser()
                    except:
                        pass
                
                # Define progress callback for this overlay
                def overlay_progress_callback(current_time, total_duration, message=None):
                    """Update progress for current overlay export."""
                    if total_duration > 0:
                        overlay_progress = (current_time / total_duration) * 100
                        file_size_percentage = 100 / total_files
                        overall_progress = file_progress + (overlay_progress * file_size_percentage / 100)
                        
                        status_msg = message or f"Encoding overlay {i+1}/{total_files}: {current_time:.1f}s / {total_duration:.1f}s"
                        self.update_progress(
                            overall_progress,
                            status_msg,
                            int(overall_progress)
                        )
                        
                        # Log detailed progress every 5 seconds
                        if int(current_time) % 5 == 0 and int(current_time) > 0:
                            self.log_status(f"    Encoding progress: {current_time:.1f}s / {total_duration:.1f}s ({overlay_progress:.1f}%)")
                            self.root.update()  # Force UI update
                
                # Export overlay video
                try:
                    # Generate frames with progress callback
                    self.log_status(f"  → Step 1: Generating overlay frames...")
                    self.root.update()
                    
                    # Export overlay video (includes frame generation and encoding)
                    export_overlay_video(
                        audio_info,
                        output_path,
                        fps=30,
                        overlay_width=overlay_width,
                        overlay_height=overlay_height,
                        progress_callback=overlay_progress_callback,
                        log_callback=self.log_status
                    )
                    
                    processed_count += 1
                    self.log_status(f"  ✓ SUCCESS: Overlay created successfully!")
                    self.log_status(f"  ✓ File: {os.path.basename(output_path)}")
                    
                    # Check if overlay was created successfully after each file
                    if not os.path.exists(output_path):
                        self.log_status(f"  ⚠ WARNING: Overlay file not found at: {output_path}")
                    else:
                        # Get file size for reporting
                        file_size_mb = os.path.getsize(output_path) / (1024 * 1024)
                        self.log_status(f"  ✓ File size: {file_size_mb:.2f} MB")
                        # Recheck existing overlays after each successful creation
                        self.log_status(f"  → Rechecking remaining files for existing overlays...")
                        existing_overlays = find_existing_overlays(self.base_output_dir)
                        
                        # Check remaining audio files in the queue to see if they now have overlays
                        remaining_files = audio_files_info[i+1:]  # Files after current one
                        newly_skipped = 0
                        for remaining_info in remaining_files:
                            remaining_path = remaining_info['path']
                            if has_existing_overlay(remaining_path, existing_overlays, self.base_output_dir):
                                # This file now has an overlay, we'll skip it when we reach it
                                remaining_info['_skip'] = True  # Mark for skipping
                                newly_skipped += 1
                        
                        if newly_skipped > 0:
                            self.log_status(f"  → Found {newly_skipped} remaining file(s) with existing overlays (will be skipped)")
                    self.log_status(f"{'=' * 70}\n")
                    self.root.update()  # Force UI update after each file
                except Exception as e:
                    error_count += 1
                    self.log_status(f"  ✗ ERROR: Failed to create overlay!")
                    self.log_status(f"  ✗ Error message: {str(e)}")
                    self.log_status(f"{'=' * 70}\n")
                    self.root.update()  # Force UI update even on error
                    continue  # Continue with next file
            
            # Close browser after processing
            if use_playwright:
                try:
                    close_browser()
                except:
                    pass
            
            # Final progress
            self.update_progress(100, "Processing complete!")
            self.log_status(f"\n{'=' * 60}")
            self.log_status(f"✓ Processing complete!")
            self.log_status(f"  Processed: {processed_count} file(s)")
            if skipped_count > 0:
                self.log_status(f"  Skipped: {skipped_count} file(s) (overlay exists)")
            if error_count > 0:
                self.log_status(f"  Errors: {error_count} file(s)")
            self.log_status(f"Output location: {self.base_output_dir}")
            
            # Encoding format info
            format_info = "MOV with ProRes 4444 (Premiere Pro compatible, alpha channel)"
            
            self.log_status(f"Format: {format_info}")
            self.log_status(f"Resolution: {overlay_width}x{overlay_height}")
            self.root.update()  # Final UI update
            
            def on_success():
                self.progress_var.set("Processing complete!")
                self.progress_percent_var.set("100%")
                
                message_text = f"Processing complete!\n\n"
                message_text += f"Processed: {processed_count} file(s)\n"
                if skipped_count > 0:
                    message_text += f"Skipped: {skipped_count} file(s) (overlay exists)\n"
                if error_count > 0:
                    message_text += f"Errors: {error_count} file(s)\n"
                message_text += f"\nOutput location:\n{self.base_output_dir}\n\n"
                message_text += f"Resolution: {overlay_width}x{overlay_height}\n"
                message_text += f"Format: {format_info}"
                
                messagebox.showinfo("Processing Complete", message_text)
                self.extract_btn.config(state="normal")
                self.cancel_btn.config(state="disabled")
                self.cancel_requested = False
            self.root.after(0, on_success)
            
        except Exception as e:
            error_message = str(e)
            
            # Close browser on error
            if use_playwright:
                try:
                    close_browser()
                except:
                    pass
            
            def on_error():
                self.progress_var.set("Error occurred")
                self.progress_percent_var.set("Error")
                self.log_status(f"\n✗ ERROR: {error_message}")
                messagebox.showerror(
                    "Error",
                    f"An error occurred while extracting overlays:\n\n{error_message}"
                )
                self.extract_btn.config(state="normal")
                self.cancel_btn.config(state="disabled")
                self.cancel_requested = False
            self.root.after(0, on_error)


def main():
    """Main function for GUI application."""
    root = tk.Tk()
    app = OverlayExtractorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

