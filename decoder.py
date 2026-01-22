import sys
import shutil
import cv2
import base64
import zlib
import numpy as np
from pathlib import Path
from typing import List, Dict, Tuple, Optional
import argparse
import protocol

# Extensions
VIDEO_EXTENSIONS = {'.avi', '.mp4', '.mov', '.mkv', '.webm'}
IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.bmp'}

class ConsoleVisualizer:
    def __init__(self, total_data_chunks):
        self.total_data_chunks = total_data_chunks
        self.total_blocks = 50 # Target width for the bar
        self.parity_found = set()
        self.data_found = set()
        self.is_tty = sys.stdout.isatty()
        self.start_time = None
        self.last_update_time = 0

    def update(self, chunks_map):
        """
        chunks_map: dict of {index: bytes}
        """
        if not self.is_tty:
            return

        # Identify what we have
        current_indices = set(chunks_map.keys())
        self.data_found = {i for i in current_indices if i < self.total_data_chunks}
        self.parity_found = {i for i in current_indices if i >= self.total_data_chunks}
        
        # Calculate Bar State
        bar_state = []
        
        # Determine scaling
        if self.total_data_chunks <= self.total_blocks:
            # 1:1 or loose mapping
            display_len = self.total_data_chunks
            chunk_per_block = 1
        else:
            display_len = self.total_blocks
            chunk_per_block = self.total_data_chunks / display_len

        for i in range(display_len):
            # Define range of chunks this block represents
            if chunk_per_block == 1:
                start_idx = i
                end_idx = i + 1
            else:
                start_idx = int(i * chunk_per_block)
                end_idx = int((i + 1) * chunk_per_block)
            
            # check coverage in this range
            count = 0
            needed = end_idx - start_idx
            if needed < 1: needed = 1 
            
            for c_idx in range(start_idx, end_idx):
                if c_idx < self.total_data_chunks and c_idx in self.data_found:
                    count += 1
            
            if count == 0:
                char = '□' 
            elif count == needed:
                char = '■'
            else:
                char = '▒'
            
            # Green for Full/Partial Data
            char = f"\033[92m{char}\033[0m" if count > 0 else char
            bar_state.append(char)
            
        bar_str = "".join(bar_state)
        
        # Parity Status
        p_count = len(self.parity_found)
        parity_str = f" | Parity: {p_count} chunks"
        if p_count > 0:
            parity_str = f"\033[94m{parity_str}\033[0m" # Blue
            
        # Stats
        import time
        if self.start_time is None:
            self.start_time = time.time()
        
        elapsed = time.time() - self.start_time
        d_count = len(self.data_found)
        total_found = len(current_indices)
        
        percent = (d_count / self.total_data_chunks) * 100
        
        # Calculate speed and ETA
        speed = total_found / elapsed if elapsed > 0.1 else 0
        remaining_chunks = self.total_data_chunks - d_count
        eta = remaining_chunks / speed if speed > 0 else 0
        
        stats = f" {d_count}/{self.total_data_chunks} ({percent:.1f}%)"
        metrics = f" | {speed:.1f} chk/s"
        if remaining_chunks > 0:
            metrics += f" | ETA: {eta:.1f}s"
            
        line = f"Data: [{bar_str}]{stats}{metrics}{parity_str}"
        
        # Print
        sys.stdout.write(f"\r\033[K{line}") # \033[K clears the line
        sys.stdout.flush()

    def finish(self):
        if self.is_tty:
            sys.stdout.write("\n")

def process_image(image_path: str, handle_callback) -> None:
    img = cv2.imread(image_path)
    if img is None:
        return
        
    data_list = detect_qr_all_scales(img)
    if data_list:
        for data in data_list:
            handle_callback(data, f"{Path(image_path).name}")

def detect_qr(img: np.ndarray) -> Optional[bytes]:
    detector = cv2.QRCodeDetector()
    data, bbox, _ = detector.detectAndDecode(img)
    if data:
        return data.encode('utf-8') # QR returns string, we need bytes (which is b64 string)
    return None

def detect_qr_all_scales(img: np.ndarray) -> List[bytes]:
    results = set()
    
    def try_detect(image):
        if image is None: return
        d = detect_qr(image)
        if d: results.add(d)
            
    # 1. Basic preprocessing
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    
    # 2. Try various versions
    try_detect(gray)
    try_detect(img)
    
    # 3. Resizing (OpenCV detector often likes specific scales)
    h, w = gray.shape[:2]
    try_detect(cv2.resize(gray, (int(w*0.75), int(h*0.75)), interpolation=cv2.INTER_AREA))
    try_detect(cv2.resize(gray, (int(w*1.5), int(h*1.5)), interpolation=cv2.INTER_CUBIC))
    try_detect(cv2.resize(gray, (int(w*2.0), int(h*2.0)), interpolation=cv2.INTER_CUBIC))
    
    # 4. Sharpening
    kernel = np.array([[-1,-1,-1], [-1,9,-1], [-1,-1,-1]])
    sharpened = cv2.filter2D(gray, -1, kernel)
    try_detect(sharpened)
    
    # 5. Thresholding (CRITICAL for pure digital QR)
    _, thresh = cv2.threshold(gray, 128, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    try_detect(thresh)
    
    return list(results)

def process_video(video_path: Path, handle_callback):
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        print(f"Error opening video {video_path}")
        return
        
    frame_count = 0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        
        frame_count += 1
        # For video, we use a balanced approach (not all scales every time for speed)
        # But if fail, try gray
        d_list = [detect_qr(frame)]
        if not d_list[0]:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            # Try Gray
            d_list.append(detect_qr(gray))
            if not d_list[-1]:
                 # Try a light sharpen on video frame if it looks blurry
                 kernel = np.array([[0,-1,0], [-1,5,-1], [0,-1,0]])
                 sharp = cv2.filter2D(gray, -1, kernel)
                 d_list.append(detect_qr(sharp))

        for d in d_list:
            if d:
                handle_callback(d, f"{video_path.name} Frame {frame_count}")
                break
            
    cap.release()
    print(f"\nVideo {video_path.name} processing complete.")

def decoder_main(input_path: str, output_path: str):
    path = Path(input_path)
    if not path.exists():
        print(f"Error: Path {input_path} not found.")
        return

    # Gather files
    files_to_process = []
    if path.is_file():
        files_to_process.append(path)
    elif path.is_dir():
        # Scan for images and videos
        for ext in IMAGE_EXTENSIONS:
            files_to_process.extend(path.glob(f"*{ext}"))
        for ext in VIDEO_EXTENSIONS:
            files_to_process.extend(path.glob(f"*{ext}"))
            
    if not files_to_process:
        print("No supported images or videos found in the input path.")
        return
        
    print(f"Found {len(files_to_process)} files to scan.")
    
    files_data = {} # {file_hash: {chunk_index: payload}}
    files_actual_lens = {} # {file_hash: {chunk_index: original_len}}
    files_meta = {} # {file_hash: ChunkHeader}
    
    # Visualizers map {file_hash: visualizer_instance}
    visualizers = {}

    def handle_read_data(data_bytes, source_info):
        try:
            # Check if valid base64
            try:
                decoded = base64.b64decode(data_bytes)
            except Exception:
                return
            
            header = protocol.parse_header(decoded)
            if not header:
                return 

            f_hash = header.file_hash
            idx = header.chunk_index
            total = header.total_chunks
            p_len = header.payload_len
            
            # Init storage if new file
            if f_hash not in files_data:
                files_data[f_hash] = {}
                files_actual_lens[f_hash] = {}
                files_meta[f_hash] = header
                # Init Visualizer
                visualizers[f_hash] = ConsoleVisualizer(total)
                if sys.stdout.isatty():
                    print(f"\nDetected File ID {f_hash:08x} (Total {total} data chunks)")

            # Store chunk if new
            if idx not in files_data[f_hash]:
                files_data[f_hash][idx] = decoded[protocol.HEADER_SIZE:] # Store payload
                files_actual_lens[f_hash][idx] = p_len
                
                # Visual Update
                if sys.stdout.isatty():
                    visualizers[f_hash].update(files_data[f_hash])
                else:
                    # Non-TTY Fallback
                    print(f"Captured Chunk {idx+1 if idx < total else f'P{idx-total+1}'}/{total} from {source_info}")
            
        except Exception as e:
            pass

    for file_path in files_to_process:
        ext = file_path.suffix.lower()
        if ext in VIDEO_EXTENSIONS:
            print(f"Processing video file: {file_path}")
            process_video(file_path, handle_read_data)
        elif ext in IMAGE_EXTENSIONS:
            if not sys.stdout.isatty():
                print(f"Scanning image {file_path.name}...", end=" ")
            
            def image_callback(data, src):
                handle_read_data(data, src)
                
            process_image(str(file_path), image_callback)
            
            if not sys.stdout.isatty():
                print("Done") 

    # Finish visualizers
    for v in visualizers.values():
        v.finish()

    # Assemble
    print("\n--- Assembly ---")
    if not files_data:
        print("No valid data found.")
        return

    import reedsolomon # Lazy import

    for fname, chunks in files_data.items():
        meta = files_meta[fname]
        total = meta.total_chunks
        actual_lens = files_actual_lens[fname]
        
        # Separate avail chunks into data and parity
        unique_indices = sorted(chunks.keys())
        data_indices = [i for i in unique_indices if i < total]
        parity_indices = [i for i in unique_indices if i >= total]
        
        num_data_found = len(data_indices)
        num_parity_found = len(parity_indices)
        
        print(f"File ID {fname:08x}: Found {num_data_found}/{total} data chunks, {num_parity_found} parity chunks.")
        
        # Check if we need recovery
        if num_data_found < total:
            total_available = num_data_found + num_parity_found
            if total_available >= total:
                print(f"Attempting recovery using Reed-Solomon ({total_available} >= {total})...")
                try:
                    max_size = 0
                    if parity_indices:
                        max_size = len(chunks[parity_indices[0]])
                    elif data_indices:
                        max_size = max(len(chunks[i]) for i in data_indices)
                    
                    recovered_list = reedsolomon.decode_erasures(max_size, total, chunks)
                    
                    # We need to know the original lengths of recovered chunks.
                    # All intermediate chunks have the same length as the FIRST chunk (index 0).
                    # Or any available data chunk index < total-1.
                    
                    ref_len = 0
                    for i in range(total - 1):
                        if i in actual_lens:
                            ref_len = actual_lens[i]
                            break
                    
                    for i, r_data in enumerate(recovered_list):
                        if i not in chunks:
                            # It was missing.
                            # Trim to correct size
                            target_l = ref_len if i < total - 1 else 0
                            # If we don't know total_len perfectly for last chunk...
                            # Actually, for the last chunk, we DON'T know the length if it was lost.
                            # BUT, zlib handles trailing nulls.
                            # For intermediate chunks, extra nulls are DEADLY.
                            
                            if target_l > 0 and len(r_data) > target_l:
                                r_data = r_data[:target_l]
                                
                            chunks[i] = r_data
                            
                    num_data_found = total 
                    print("Recovery successful.")
                    
                except Exception as e:
                    print(f"Recovery failed: {e}")
            else:
                 print(f"Not enough chunks for recovery (Need {total}, Have {total_available}).")
        
        if num_data_found == total:
            print("Reassembling...")
            sorted_payloads = []
            try:
                for i in range(total):
                    p = chunks[i]
                    sorted_payloads.append(p)
                
                full_compressed = b"".join(sorted_payloads)
                
                try:
                    restored_data_packed = protocol.decompress_data(full_compressed)
                except zlib.error:
                    restored_data_packed = protocol.decompress_data(full_compressed.rstrip(b'\0'))
                
                # Try to unpack metadata (filename)
                orig_filename_raw, restored_data = protocol.unpack_with_meta(restored_data_packed)
                
                # Sanitize filename
                orig_filename = None
                if orig_filename_raw:
                    # Remove invalid path chars and prevent directory traversal
                    clean_name = "".join(c for c in orig_filename_raw if c.isalnum() or c in "._- ").strip()
                    if clean_name and not clean_name.startswith((".", "/ ", "\\")):
                        orig_filename = clean_name
                
                target_path = Path(output_path)
                
                # Determine final filename
                if target_path.is_dir():
                    # If output is a directory, use the original filename or fallback to FileID
                    if orig_filename:
                        target_file = target_path / orig_filename
                    else:
                        target_file = target_path / f"restored_{fname:08x}.bin"
                elif target_path.suffix == "":
                    # It looks like a directory path that doesn't exist yet
                    target_path.mkdir(parents=True, exist_ok=True)
                    if orig_filename:
                        target_file = target_path / orig_filename
                    else:
                        target_file = target_path / f"restored_{fname:08x}.bin"
                else:
                    # Specific output filename was provided
                    if len(files_data) > 1:
                        # Multiple files but one output name -> adjust name to avoid overwrite
                        stem = target_path.stem
                        suffix = target_path.suffix
                        target_file = target_path.parent / f"{stem}_{fname:08x}{suffix}"
                        target_path.parent.mkdir(parents=True, exist_ok=True)
                    else:
                        target_file = target_path
                        target_path.parent.mkdir(parents=True, exist_ok=True)
                
                with open(target_file, "wb") as f:
                    f.write(restored_data)
                    
                print(f"Success! Saved {total} chunks to {target_file}")
                if orig_filename:
                    print(f"Original filename: {orig_filename}")
                
            except Exception as e:
                print(f"Assembly Failed: {e}")
        else:
            missing = [i for i in range(total) if i not in chunks]
            print(f"Incomplete. Missing chunks indices: {missing}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Decode QR Codes to File")
    parser.add_argument("input_path", help="Path to image, video or directory")
    parser.add_argument("output_path", help="Output directory or filename")
    
    args = parser.parse_args()
    try:
        decoder_main(args.input_path, args.output_path)
    except KeyboardInterrupt:
        print("\nAborted by user.")
