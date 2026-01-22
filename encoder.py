import argparse
import os
import qrcode
from pathlib import Path
import protocol
import base64
import cv2
import numpy as np
import math
import reedsolomon

def generate_qr_codes(input_file: str, output_dir: str, chunk_size: int, video_mode: bool = False, fps: int = 3, redundancy: float = 3.0, error_level: str = 'M'):
    path = Path(input_file)
    if not path.exists():
        print(f"Error: File {input_file} not found.")
        return

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    
    print(f"Reading {input_file}...")
    with open(path, "rb") as f:
        data = f.read()
    
    print(f"Original size: {len(data)} bytes")
    # Pack metadata (filename) before compression
    meta_packed = protocol.pack_with_meta(path.name, data)
    compressed = protocol.compress_data(meta_packed)
    print(f"Compressed size: {len(compressed)} bytes (with metadata)")
    
    # Reserve space for Base64 expansion (~33% increase)
    # effective_chunk_size = int(chunk_size * 0.73) # Safety margin
    # Re-apply the even-size fix
    effective_chunk_size = int(chunk_size * 0.73)
    if effective_chunk_size % 2 != 0:
        effective_chunk_size -= 1
    if effective_chunk_size < 2:
        effective_chunk_size = 2
    
    # Generate data chunks
    data_chunks_tuples = list(protocol.chunk_data(compressed, effective_chunk_size))
    raw_chunks = [c[0] for c in data_chunks_tuples]
    total_chunks = len(raw_chunks)
    
    # Calculate redundancy
    num_parity = math.ceil(total_chunks * redundancy / 100.0)
    if redundancy > 0 and num_parity == 0 and total_chunks > 0:
        num_parity = 1
        
    print(f"Generating {total_chunks} data chunks + {num_parity} parity chunks ({redundancy}% redundancy)...")
    
    final_chunks = list(data_chunks_tuples)
    
    if num_parity > 0:
        # Extract payloads
        chunk_payloads = []
        for c in raw_chunks:
             chunk_payloads.append(c[protocol.HEADER_SIZE:])
        
        # Pad payloads (RS needs uniform length)
        max_payload_len = max(len(p) for p in chunk_payloads)
        padded_payloads = [p.ljust(max_payload_len, b'\0') for p in chunk_payloads]
        
        # Calculate file_hash from first chunk
        first_header = protocol.parse_header(raw_chunks[0])
        file_hash = first_header.file_hash if first_header else 0

        # Encode
        print("Calculating parity...")
        parity_data_blocks = reedsolomon.encode_erasures(padded_payloads, num_parity)
        print() # Newline to finish progress
        
        # Create Headers for Parity
        for i, p_data in enumerate(parity_data_blocks):
            p_header = protocol.create_header(
                file_hash, 
                total_chunks, 
                total_chunks + i, 
                p_data
            )
            final_chunks.append((p_header + p_data, total_chunks + i, total_chunks))

    # Mapping for QR Error Correction Levels
    ec_mapping = {
        'L': qrcode.constants.ERROR_CORRECT_L,
        'M': qrcode.constants.ERROR_CORRECT_M,
        'Q': qrcode.constants.ERROR_CORRECT_Q,
        'H': qrcode.constants.ERROR_CORRECT_H
    }
    qr_ec = ec_mapping.get(error_level.upper(), qrcode.constants.ERROR_CORRECT_M)

    total_items = len(final_chunks)
    video_writer = None
    frame_size = None
    
    from tqdm import tqdm
    pbar = tqdm(final_chunks, desc="Generating QR Codes", unit="chunk")
    
    for chunk_bytes, idx, total_data_count in pbar:
        # Create QR code
        b64_data = base64.b64encode(chunk_bytes)
        
        qr = qrcode.QRCode(
             version=None, # Auto
             error_correction=qr_ec,
             box_size=10,
             border=4,
        )
        qr.add_data(b64_data)
        qr.make(fit=True)
        
        # Convert to CV2 image
        pil_img = qr.make_image(fill_color="black", back_color="white")
        cv_img = np.array(pil_img.convert('RGB'))
        cv_img = cv_img[:, :, ::-1].copy()
        
        # Add symmetric border
        cv_img = cv2.copyMakeBorder(cv_img, 60, 60, 60, 60, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        
        # Add Watermark
        if idx >= total_data_count:
            display_text = f"P{idx - total_data_count + 1}/{num_parity}"
            color = (255, 0, 0)
        else:
            display_text = f"{idx + 1}/{total_data_count}"
            color = (0, 0, 255)
            
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = 1
        thickness = 2
        cv2.putText(cv_img, display_text, (60, 45), font, font_scale, color, thickness, cv2.LINE_AA)
        
        if video_mode:
            h, w = cv_img.shape[:2]
            if video_writer is None:
                video_filename = out_path / f"{path.stem}.avi"
                fourcc = cv2.VideoWriter_fourcc(*'MJPG')
                video_writer = cv2.VideoWriter(str(video_filename), fourcc, fps, (w, h))
                frame_size = (w, h)
                print(f"Created video file: {video_filename}")
            
            if (w, h) != frame_size:
                cv_img = cv2.resize(cv_img, frame_size)
            
            for _ in range(10):
                video_writer.write(cv_img)
            
            # print(f"Processed chunk {idx + 1 if idx < total_data_count else 'P'+str(idx-total_data_count+1)}", end='\r')
                
        else:
            filename = f"{path.stem}_{idx+1:04d}_{total_data_count}.png"
            cv2.imwrite(str(out_path / filename), cv_img)
            # print(f"Saved {idx + 1}", end='\r')
            
    if video_writer:
        video_writer.release()
        print(f"\nVideo saved to {output_dir}")
    else:
        print(f"\nDone. Saved to {output_dir}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Encode file to QR Codes")
    parser.add_argument("input_file", help="Path to input file")
    parser.add_argument("--output-dir", "-o", default="qrcodes", help="Output directory")
    parser.add_argument("--chunk-size", "-s", type=int, default=250, help="Max data bytes per QR code")
    parser.add_argument("--video", action="store_true", help="Output as video file (.avi)")
    parser.add_argument("--fps", type=int, default=3, help="Frames per second for video output")
    parser.add_argument("--redundancy", "-r", type=float, default=3.0, help="Percentage of redundancy (default 3.0)")
    parser.add_argument("--error-correction", "-e", choices=['L', 'M', 'Q', 'H'], default='M', help="QR Code Error Correction Level (L/M/Q/H, default M)")
    
    args = parser.parse_args()
    generate_qr_codes(args.input_file, args.output_dir, args.chunk_size, args.video, args.fps, args.redundancy, args.error_correction)
