#!/usr/bin/env python3
"""
CLI Version of Overlay Extraction Script
Automatically extracts music overlay videos from audio files.
No user interaction required - processes all files that need overlays.
"""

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
        print("ERROR: Could not import overlay modules.")
        print("Please ensure player_overlay.py or player_overlay_playwright.py is in the same directory.")
        sys.exit(1)


# Hardcoded directories (CLI configuration)
BASE_INPUT_DIR = r"E:\LoFi\Songs"
BASE_OUTPUT_DIR = r"E:\LoFi\Overlay"

# Default dimensions (9:2 ratio)
DEFAULT_WIDTH = 900
DEFAULT_HEIGHT = 200

# Fade durations (5 seconds each)
FADE_IN_DURATION = 5.0
FADE_OUT_DURATION = 5.0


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


def generate_single_track_overlay_frames(audio_file_info, fps=30, overlay_width=DEFAULT_WIDTH, overlay_height=DEFAULT_HEIGHT, progress_callback=None):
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
    
    # Calculate fade frames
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


def export_overlay_video(audio_file_info, output_path, fps=30, overlay_width=DEFAULT_WIDTH, overlay_height=DEFAULT_HEIGHT, progress_callback=None, log_callback=None):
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


def find_existing_overlays(directory):
    """
    Find all existing overlay files in directory and all subdirectories.
    Returns a set of normalized base names (without _overlay.mov suffix).
    """
    overlay_files = set()
    
    if not os.path.exists(directory):
        return overlay_files
    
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
    
    # Clean the name (same logic as in get_output_path_for_audio)
    safe_name = "".join(c for c in audio_name_without_ext if c.isalnum() or c in (' ', '-', '_')).strip()
    safe_name = safe_name.replace(' ', '_')
    
    if not safe_name:
        return False
    
    # Normalize for comparison
    normalized = safe_name.lower().strip()
    
    # Check if this normalized name exists in the overlay set
    return normalized in existing_overlays


def print_progress(current, total, message=""):
    """Print progress in a friendly CLI format."""
    if total > 0:
        percent = (current / total) * 100
        if message:
            print(f"  [{percent:.1f}%] {message}")
        else:
            print(f"  [{percent:.1f}%] Processing...")


def main():
    """Main CLI function - automatically processes all files."""
    print("=" * 70)
    print("Overlay Extraction Tool (CLI)")
    print("=" * 70)
    print()
    
    # Check FFmpeg availability
    print("Checking FFmpeg installation...")
    if not check_ffmpeg_available():
        print("ERROR: FFmpeg is not installed or not in your system PATH.")
        print("Please install FFmpeg:")
        print("  Windows: Download from https://ffmpeg.org/download.html")
        print("  macOS: brew install ffmpeg")
        print("  Linux: sudo apt-get install ffmpeg")
        sys.exit(1)
    print("✓ FFmpeg found")
    print()
    
    # Check input directory
    print(f"Input directory: {BASE_INPUT_DIR}")
    if not os.path.exists(BASE_INPUT_DIR):
        print(f"ERROR: Input directory does not exist: {BASE_INPUT_DIR}")
        sys.exit(1)
    print("✓ Input directory exists")
    print()
    
    # Create output directory if it doesn't exist
    print(f"Output directory: {BASE_OUTPUT_DIR}")
    try:
        os.makedirs(BASE_OUTPUT_DIR, exist_ok=True)
        print("✓ Output directory ready")
    except Exception as e:
        print(f"ERROR: Cannot create output directory: {e}")
        sys.exit(1)
    print()
    
    # Find all audio files
    print("Scanning for audio files...")
    try:
        audio_files = find_all_audio_files(BASE_INPUT_DIR)
        print(f"✓ Found {len(audio_files)} audio file(s)")
    except Exception as e:
        print(f"ERROR: Failed to scan for audio files: {e}")
        sys.exit(1)
    
    if len(audio_files) == 0:
        print("No audio files found. Exiting.")
        sys.exit(0)
    print()
    
    # Find existing overlays
    print("Checking for existing overlay files...")
    existing_overlays = find_existing_overlays(BASE_OUTPUT_DIR)
    print(f"✓ Found {len(existing_overlays)} existing overlay(s)")
    print()
    
    # Filter out files that already have overlays
    files_to_process = []
    skipped_files = []
    
    for audio_file in audio_files:
        if has_existing_overlay(audio_file, existing_overlays, BASE_OUTPUT_DIR):
            skipped_files.append(audio_file)
        else:
            files_to_process.append(audio_file)
    
    if len(skipped_files) > 0:
        print(f"ℹ Skipping {len(skipped_files)} file(s) that already have overlays")
    print()
    
    if len(files_to_process) == 0:
        print("All audio files already have overlays. Nothing to process.")
        sys.exit(0)
    
    # Get audio files info
    print("Reading audio file information...")
    try:
        audio_files_info = get_audio_files_info(files_to_process)
        print(f"✓ Read information for {len(audio_files_info)} file(s)")
    except Exception as e:
        print(f"ERROR: Failed to read audio files: {e}")
        sys.exit(1)
    print()
    
    # Close any existing browser before processing
    if use_playwright:
        try:
            close_browser()
        except:
            pass
    
    # Process each file
    print("=" * 70)
    print(f"Processing {len(audio_files_info)} file(s) at {DEFAULT_WIDTH}x{DEFAULT_HEIGHT}...")
    print("=" * 70)
    print()
    
    processed_count = 0
    skipped_count = len(skipped_files)
    error_count = 0
    
    for i, audio_info in enumerate(audio_files_info):
        track_path = audio_info['path']
        track_duration = audio_info['duration']
        
        # Calculate output path preserving folder structure
        output_dir, output_filename = get_output_path_for_audio(track_path, BASE_INPUT_DIR)
        base_output_path = os.path.join(output_dir, output_filename)
        
        # Check if overlay already exists (double-check)
        if os.path.exists(base_output_path):
            skipped_count += 1
            print(f"[{i+1}/{len(audio_files_info)}] SKIP: {os.path.basename(track_path)} (overlay exists)")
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
        
        # Display file info
        print(f"[{i+1}/{len(audio_files_info)}] Processing: {os.path.basename(track_path)}")
        print(f"  Track: {track_name}")
        print(f"  Duration: {track_duration:.2f}s ({track_duration/60:.2f} min)")
        print(f"  Output: {os.path.relpath(output_path, BASE_OUTPUT_DIR)}")
        
        # Define progress callback
        def progress_callback(current_time, total_duration, message=None):
            if total_duration > 0:
                percent = (current_time / total_duration) * 100
                if message:
                    print(f"  [{percent:.1f}%] {message}")
        
        # Define log callback
        def log_callback(message):
            print(f"  {message}")
        
        # Export overlay video
        try:
            export_overlay_video(
                audio_info,
                output_path,
                fps=30,
                overlay_width=DEFAULT_WIDTH,
                overlay_height=DEFAULT_HEIGHT,
                progress_callback=progress_callback,
                log_callback=log_callback
            )
            
            # Verify file was created
            if os.path.exists(output_path):
                file_size_mb = os.path.getsize(output_path) / (1024 * 1024)
                print(f"  ✓ SUCCESS: Overlay created ({file_size_mb:.2f} MB)")
                processed_count += 1
            else:
                print(f"  ✗ ERROR: Overlay file was not created")
                error_count += 1
            
        except Exception as e:
            print(f"  ✗ ERROR: {str(e)}")
            error_count += 1
        
        print()
    
    # Close browser after processing
    if use_playwright:
        try:
            close_browser()
        except:
            pass
    
    # Final summary
    print("=" * 70)
    print("Processing Complete!")
    print("=" * 70)
    print(f"  Processed: {processed_count} file(s)")
    if skipped_count > 0:
        print(f"  Skipped: {skipped_count} file(s) (overlay exists)")
    if error_count > 0:
        print(f"  Errors: {error_count} file(s)")
    print(f"  Resolution: {DEFAULT_WIDTH}x{DEFAULT_HEIGHT}")
    print(f"  Format: MOV with ProRes 4444 (Premiere Pro compatible, alpha channel)")
    print(f"  Output location: {BASE_OUTPUT_DIR}")
    print()


if __name__ == "__main__":
    main()

