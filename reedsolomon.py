import protocol
import random

# GF(2^8) arithmetic with primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11d)
# This is a common choice (e.g., used in AES, though AES is 0x11b, QR uses 0x11d).
# 0x11d = 285
PRIM_POLY = 0x11d

exp_table = [0] * 512
log_table = [0] * 256

def init_tables():
    x = 1
    for i in range(255):
        exp_table[i] = x
        log_table[x] = i
        x <<= 1
        if x & 0x100:
            x ^= PRIM_POLY
    
    # Duplicate for easier lookup (avoid modulo)
    for i in range(255, 512):
        exp_table[i] = exp_table[i - 255]

init_tables()

def gf_mul(a, b):
    if a == 0 or b == 0:
        return 0
    return exp_table[log_table[a] + log_table[b]]

def gf_div(a, b):
    if b == 0:
        raise ZeroDivisionError("GF(256) division by zero")
    if a == 0:
        return 0
    # log(a) - log(b) + 255 (to keep positive) % 255
    # Since exp_table is duplicated, we can just do log[a] - log[b] + 255
    return exp_table[log_table[a] - log_table[b] + 255]

def gf_inv(a):
    if a == 0:
        raise ZeroDivisionError("GF(256) inversion of zero")
    return exp_table[255 - log_table[a]]

class Matrix:
    def __init__(self, rows, cols, data=None):
        self.rows = rows
        self.cols = cols
        if data:
            self.data = data
        else:
            self.data = [[0] * cols for _ in range(rows)]

    def __getitem__(self, idx):
        return self.data[idx]

    @staticmethod
    def identity(n):
        m = Matrix(n, n)
        for i in range(n):
            m[i][i] = 1
        return m

    @staticmethod
    def vandermonde(rows, cols):
        # V[i][j] = i^j
        # But for RS, common construction:
        # Code words = Data * G
        # G = [ I | P ]
        # P is Vandermonde-like.
        # Let's use a standard Vandermonde matrix for the encoding part.
        # Actually, for systematic coding, we want G = [ I_k | P ]
        # where P is k x m.
        # We can construct P using Cauchy matrix or Vandermonde.
        # Let's use simple Vandermonde construction for the whole code generator
        # and transform it to systematic form, or just direct P construction.
        
        # Simple approach for systematic RS:
        # Evaluating polynomial at points.
        # Data D(x) = d0 + d1*x + ... + d_{k-1}*x^{k-1}
        # Parity P_0 = D(0) -- wait 0 is usually d0.
        # Let's evaluate at k, k+1, ... k+m-1 ?
        #
        # A clearer matrix approach:
        # Generator Matrix G (k x (k+m))
        # First k columns are Identity (Systematic).
        # Last m columns are Cauchy matrix C_ij = 1 / (x_i + y_j)
        # Cauchy matrices are MDS (Maximum Distance Separable) and invertible.
        # x_i, y_j must be distinct elements of GF(256).
        
        m = Matrix(rows, cols)
        # Using Cauchy matrix for the whole thing to ensure invertibility,
        # then Gaussian elimination to make it systematic?
        # Or just build the Parity part directly if we know the systematic part is I.
        # Let's stick to Cauchy for the submatrix P.
        # Rows = k (inputs)
        # Cols = m (parity outputs)
        
        # X = [0, ..., k-1] (for rows)
        # Y = [k, ..., k+m-1] (for cols)
        # P_ij = 1 / (X_i ^ Y_j) (X and Y must be distinct elements)
        
        # We will need more complex handling if k+m > 256 (not supported by this simple logic).
        # Max chunk count < 256 for this simple implementation?
        # Protocol supports 65535 chunks. GF(2^8) isn't enough for direct RS if n > 256.
        # Wait, standard RS over GF(256) IS limited to block length 255.
        
        # CRITICAL CHECK:
        # If the file is large, we might have thousands of chunks.
        # RS over GF(256) cannot handle > 255 blocks in a single codeword.
        # Solution:
        # 1. Increase field size GF(2^16).
        # 2. Interleave chunks (multiple RS blocks).
        
        # Given the "User Request" for "small amount of lost chunks" and "about 1% to 5%",
        # simple interleaving is best.
        # We process chunks in stripes.
        # Stripe 0: Chunk 0, Chunk 255, Chunk 510... (No that's grouping)
        # Better:
        # Group chunks into blocks of size, say, 200 (k=200).
        # Compute parity for this block.
        #
        # Let's verify constraints.
        # If we use GF(2^16), we can handle 65535 chunks in one go.
        # Implementation of GF(2^16) is slower but Python handles large ints fine.
        # Precomputed tables for GF(2^16) would be 64k entries (Ok).
        #
        # Let's switch to GF(2^16) to support "infinite" file size per protocol (up to 65535).
        return m

# --- GF(2^16) Logic ---
# Primitive polynomial for GF(2^16): x^16 + x^12 + x^3 + x + 1 (0x1100B)
PRIM_POLY_16 = 0x1100B
exp_table_16 = []
log_table_16 = {}

def init_tables_16():
    global exp_table_16, log_table_16
    if exp_table_16: return
    
    exp_table_16 = [0] * 131072 # 2 * 65536
    log_table_16 = [0] * 65536
    
    x = 1
    for i in range(65535):
        exp_table_16[i] = x
        log_table_16[x] = i
        x <<= 1
        if x & 0x10000:
            x ^= PRIM_POLY_16
            
    # Duplicate
    for i in range(65535, 131072):
        exp_table_16[i] = exp_table_16[i - 65535]

init_tables_16()

def gf_mul_16(a, b):
    if a == 0 or b == 0: return 0
    return exp_table_16[log_table_16[a] + log_table_16[b]]

def gf_div_16(a, b):
    if b == 0: raise ZeroDivisionError
    if a == 0: return 0
    return exp_table_16[log_table_16[a] - log_table_16[b] + 65535]

def gf_inv_16(a):
    if a == 0: raise ZeroDivisionError
    return exp_table_16[65535 - log_table_16[a]]


class Matrix16:
    def __init__(self, rows, cols, data=None):
        self.rows = rows
        self.cols = cols
        self.data = data if data else [[0]*cols for _ in range(rows)]

    def __getitem__(self, idx): return self.data[idx]

    @staticmethod
    def cauchy(rows, cols):
        # Cauchy matrix for RS
        # P_ij = 1 / (X_i + Y_j)
        # X = [0..rows-1], Y = [rows..rows+cols-1]
        m = Matrix16(rows, cols)
        for i in range(rows):
            for j in range(cols):
                val = gf_inv_16(i ^ (rows + j)) # Use XOR for add in GF(2^n)
                m[i][j] = val
        return m

    def multiply(self, other):
        # Standard matrix mul
        if self.cols != other.rows: raise ValueError("Dim mismatch")
        res = Matrix16(self.rows, other.cols)
        for i in range(self.rows):
            for j in range(other.cols):
                acc = 0
                for k in range(self.cols):
                    acc ^= gf_mul_16(self.data[i][k], other.data[k][j])
                res[i][j] = acc
        return res
    
    def invert(self):
        # Gauss-Jordan
        n = self.rows
        if n != self.cols: raise ValueError("Not square")
        
        aug = [row[:] + [0]*n for row in self.data]
        for i in range(n):
            aug[i][n+i] = 1
            
        for i in range(n):
            # Pivot
            pivot = aug[i][i]
            if pivot == 0:
                # Find swap
                for j in range(i+1, n):
                    if aug[j][i] != 0:
                        aug[i], aug[j] = aug[j], aug[i]
                        pivot = aug[i][i]
                        break
                if pivot == 0: raise ValueError("Singular matrix")
                
            inv_pivot = gf_inv_16(pivot)
            for j in range(2*n):
                aug[i][j] = gf_mul_16(aug[i][j], inv_pivot)
                
            for k in range(n):
                if k != i:
                    factor = aug[k][i]
                    if factor != 0:
                        for j in range(2*n):
                            aug[k][j] ^= gf_mul_16(factor, aug[i][j])
                            
        inv = Matrix16(n, n)
        for i in range(n):
            inv.data[i] = aug[i][n:]
        return inv

def encode_erasures(data_chunks: list[bytes], m_parity: int) -> list[bytes]:
    """
    Encodes k chunks into m parity chunks.
    Total k + m chunks.
    Assumes all chunks are same length.
    """
    if not data_chunks: return []
    k = len(data_chunks)
    size = len(data_chunks[0])
    
    # We treat bytes as values. Wait. 
    # Bytes are 8-bit. GF(2^16) needs 16-bit values.
    # We must unpack bytes to uint16.
    # Pad if odd length.
    
    def bytes_to_u16(b):
        if len(b) % 2 != 0: b += b'\0'
        # Little endian or Big, doesn't matter as long as consistent
        import struct
        return list(struct.unpack(f'>{len(b)//2}H', b))
        
    def u16_to_bytes(u):
        import struct
        return struct.pack(f'>{len(u)}H', *u)
        
    u16_chunks = [bytes_to_u16(c) for c in data_chunks]
    
    # Parity Matrix: k rows, m cols
    # Input Vector: k rows, 1 col (conceptually, we run for each u16 index)
    # Actually: Result = Data_Row * P_Matrix ?
    # Let's say Data is 1 x k. Result = D * G. G=[I|P]. Result=[D | D*P].
    # So Parity Row = Data Row * P.
    # Data Row: [u16_0, u16_1, ... u16_{k-1}]
    # P is k x m.
    
    P = Matrix16.cauchy(k, m_parity)
    
    # We can transpose loop:
    # Parity Chunks = P.T * Data_Chunks (treated as vectors)
    # Output: m lists of u16
    
    parity_u16 = [[0] * len(u16_chunks[0]) for _ in range(m_parity)]
    
    # Optimize: Precompute rows of P
    # For each word index in chunks:
    #   vector d = [chunk0[i], chunk1[i]...]
    #   parity values = d * P
    
    # This is slow in pure python.
    # Optimization: inner loop over columns of P (parity chunks)
    # ParityChunk[j] = sum(DataChunk[i] * P[i][j])
    
    chunk_len_u16 = len(u16_chunks[0])
    from tqdm import tqdm
    
    for p_idx in tqdm(range(m_parity), desc="Calculating parity", unit="chunk", leave=False):
        col = [P[r][p_idx] for r in range(k)]
        
        # Calculate Parity Chunk p_idx
        # Sum of (DataChunk[r] scaled by col[r])
        
        # Create buffer
        p_buff = [0] * chunk_len_u16
        
        for r in range(k):
            coef = col[r]
            if coef == 0: continue
            
            src = u16_chunks[r]
            
            # Vector scale add
            for i in range(chunk_len_u16):
                val = gf_mul_16(src[i], coef)
                p_buff[i] ^= val
                
        parity_u16[p_idx] = p_buff
        
    # Convert back to bytes
    return [u16_to_bytes(p) for p in parity_u16]

def decode_erasures(max_size: int, k: int, chunks: dict[int, bytes]) -> list[bytes]:
    """
    Recovers standard data chunks (indices 0 to k-1).
    chunks: dict of index -> data. Index can be >= k (parity).
    """
    available_indices = sorted(chunks.keys())
    # We need exactly k chunks to solve.
    if len(available_indices) < k:
        raise ValueError("Not enough chunks")
        
    use_indices = available_indices[:k]
    
    # We want to solve x from A*x = b
    # x is original data vector (chunk 0..k-1)
    # b is available data vector
    # A is submatrix of G' corresponding to rows of use_indices.
    # But wait, original formulation: Code = Data * G.
    # Code_j corresponds to column j of G.
    # G = [I | P].
    # So if index < k, column is e_index.
    # If index >= k, column is column (index-k) of P.
    
    # We act on each word separately, but matrix A is constant.
    # Construct A (k x k).
    
    A_rows = []
    
    P_full = Matrix16.cauchy(k, max(use_indices) - k + 1) # Generate enough parity columns
    
    for idx in use_indices:
        row = [0] * k
        if idx < k:
            row[idx] = 1
        else:
            # It's a parity chunk.
            # Row in logic? No, formulation:
            # c_j = sum_{i=0}^{k-1} d_i * G_{i,j}
            # So standard linear system Ax=b where x is [d_0...d_{k-1}]
            # Each 'measurement' c_j gives a row in A:
            # A_row = column j of G.
            # G column j (for parity j') is P column j'.
            # P is k x m. P column has k entries.
            # So A_row = [P_{0, j'}, P_{1, j'}, ... P_{k-1, j'}]
            
            parity_idx = idx - k
            # Column parity_idx of P
            for r in range(k):
                row[r] = P_full[r][parity_idx]
        
        A_rows.append(row)
        
    A = Matrix16(k, k, A_rows)
    invA = A.invert()
    
    # Now x = invA * b
    # x_i = sum_j (invA_{i,j} * b_j)
    # d_i = sum_j (invA_{i,j} * chunk_{use_indices[j]})
    
    # Decode
    # Prepare inputs
    def bytes_to_u16(b):
        pad = b''
        if len(b) % 2 != 0: 
            pad = b'\0'
            b += pad
        import struct
        return list(struct.unpack(f'>{len(b)//2}H', b)), len(pad)

    def u16_to_bytes(u, pad_len):
        import struct
        return struct.pack(f'>{len(u)}H', *u)
        
    inputs = []
    pads = []
    
    # Ensure all chunks are same size. 
    # Real chunks might differ only if last chunk is smaller?
    # No, protocol assumes chunks are mostly equal, but last data chunk might be small. 
    # Parity chunks must be size of largest data chunk?
    # Protocol: `chunk_data` makes chunks. Last one is short.
    # Padding: We should assume max_size.
    # Input dict `chunks` has payloads.
    
    # Normalize size
    real_max = max(len(v) for v in chunks.values())
    
    inputs_u16 = []
    
    for idx in use_indices:
        d = chunks[idx]
        if len(d) < real_max:
            d = d + b'\0' * (real_max - len(d))
        u, p_len = bytes_to_u16(d)
        inputs_u16.append(u)
        
    res_u16 = [[0] * len(inputs_u16[0]) for _ in range(k)]
    
    for i in range(k): # For each output data chunk d_i
        # Row i of invA
        row = invA[i]
        
        # d_i = sum(row[j] * input[j])
        out_buf = res_u16[i]
        
        for j in range(k):
            coef = row[j]
            if coef == 0: continue
            src = inputs_u16[j]
            for w in range(len(src)):
                out_buf[w] ^= gf_mul_16(src[w], coef)
                
    # Convert back
    results = []
    for i, r in enumerate(res_u16):
        # We need to know original size.
        # If we recovered a data chunk that we "already had" (not erased), we know size.
        # If we recovered a missing one, we don't know size implicitly, but it's <= max.
        # We can assume padding is zero.
        # The protocol stores `payload_len` in header! 
        # But `decode_erasures` is called with bytes only.
        # The caller should handle truncation based on header if available?
        # Or we just return full size and caller (which has header for at least one chunk) knows?
        # Wait, if we lost chunk X, we lost its header too.
        # So we don't know the exact length of chunk X.
        # BUT, `protocol.decompress` doesn't care about trailing zeros usually?
        # Zlib frame has checks.
        # Or, we pad to consistent size during encoding.
        # The encoder implementation currently makes variable sized last chunk.
        # We should PAD the last chunk to match others for RS to work cleanly, 
        # OR we just handle the padding zeros which decode to zeros.
        # Safest: Return full padded bytes.
        results.append(u16_to_bytes(r, 0)) # No unpad here, caller handles
        
    return results
