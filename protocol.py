import struct
import zlib
import os
import math
from typing import List, Tuple, Generator, Optional
from dataclasses import dataclass

# Magic bytes "QT" (QR Transporter)
MAGIC = b'QT'
VERSION = 1
# Format: Magic(2s), Version(B), FileHash(I), TotalChunks(H), ChunkIndex(H), PayloadLen(H), CRC32(I)
# >2s B I H H H I
# Size: 2 + 1 + 4 + 2 + 2 + 2 + 4 = 17 bytes
HEADER_FORMAT = '>2sB I H H H I'
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

@dataclass
class ChunkHeader:
    magic: bytes
    version: int
    file_hash: int
    total_chunks: int
    chunk_index: int
    payload_len: int
    crc32: int

    @property
    def is_valid(self) -> bool:
        return self.magic == MAGIC and self.version == VERSION

def create_header(file_hash: int, total_chunks: int, chunk_index: int, payload_data: bytes) -> bytes:
    """
    Creates a binary header for a chunk.
    """
    payload_len = len(payload_data)
    crc = zlib.crc32(payload_data) & 0xFFFFFFFF
    
    return struct.pack(
        HEADER_FORMAT,
        MAGIC,
        VERSION,
        file_hash,
        total_chunks,
        chunk_index,
        payload_len,
        crc
    )

def parse_header(data: bytes) -> Optional[ChunkHeader]:
    """
    Parses the header from the beginning of a byte chunk.
    Returns ChunkHeader or None if size is insufficient.
    """
    if len(data) < HEADER_SIZE:
        return None
        
    header_bytes = data[:HEADER_SIZE]
    unpacked = struct.unpack(HEADER_FORMAT, header_bytes)
    
    return ChunkHeader(
        magic=unpacked[0],
        version=unpacked[1],
        file_hash=unpacked[2],
        total_chunks=unpacked[3],
        chunk_index=unpacked[4],
        payload_len=unpacked[5],
        crc32=unpacked[6]
    )

def calculate_file_hash(data: bytes) -> int:
    """
    Returns the first 4 bytes of SHA256 as an integer for identification.
    Or simply use CRC32 of the whole file if preferred, but SHA256 is safer for collisions.
    Let's use CRC32 for simplicity and speed as 'file_id' since we just need to group chunks.
    """
    return zlib.crc32(data) & 0xFFFFFFFF

def compress_data(data: bytes) -> bytes:
    return zlib.compress(data, level=9)

def decompress_data(data: bytes) -> bytes:
    return zlib.decompress(data)

def pack_with_meta(filename: str, data: bytes) -> bytes:
    """
    Prefixes data with filename metadata.
    Format: [FilenameLen(1 byte)] [Filename(UTF-8)] [Data]
    """
    name_bytes = filename.encode('utf-8')
    if len(name_bytes) > 255:
        name_bytes = name_bytes[:255].decode('utf-8', errors='ignore').encode('utf-8')
    return struct.pack('B', len(name_bytes)) + name_bytes + data

def unpack_with_meta(packed_data: bytes) -> Tuple[Optional[str], bytes]:
    """
    Unpacks filename and original data.
    """
    if len(packed_data) < 1:
        return None, packed_data
    
    name_len = struct.unpack('B', packed_data[:1])[0]
    if len(packed_data) < 1 + name_len:
        return None, packed_data
    
    filename = packed_data[1:1+name_len].decode('utf-8', errors='replace')
    data = packed_data[1+name_len:]
    return filename, data

def chunk_data(data: bytes, max_payload_size: int) -> Generator[Tuple[bytes, int, int], None, None]:
    """
    Splits data into chunks with headers.
    Returns generator of (full_chunk_bytes, chunk_index, total_chunks)
    """
    total_len = len(data)
    total_chunks = math.ceil(total_len / max_payload_size)
    
    if total_chunks > 65535:
        raise ValueError(f"Data too large, results in {total_chunks} chunks (max 65535)")
    
    file_hash = calculate_file_hash(data)
    
    for i in range(total_chunks):
        start = i * max_payload_size
        end = min(start + max_payload_size, total_len)
        payload = data[start:end]
        
        header = create_header(file_hash, total_chunks, i, payload)
        yield header + payload, i, total_chunks
