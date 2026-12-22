import unittest

import protocol


class TestProtocol(unittest.TestCase):
    def test_header_round_trip(self):
        payload = b'hello world'
        header_bytes = protocol.create_header(0x12345678, 3, 1, payload)
        self.assertEqual(len(header_bytes), protocol.HEADER_SIZE)

        header = protocol.parse_header(header_bytes)
        self.assertIsNotNone(header)
        self.assertTrue(header.is_valid)
        self.assertEqual(header.magic, protocol.MAGIC)
        self.assertEqual(header.version, protocol.VERSION)
        self.assertEqual(header.file_hash, 0x12345678)
        self.assertEqual(header.total_chunks, 3)
        self.assertEqual(header.chunk_index, 1)
        self.assertEqual(header.payload_len, len(payload))
        self.assertEqual(header.crc32, protocol.zlib.crc32(payload) & 0xFFFFFFFF)

    def test_short_header(self):
        self.assertIsNone(protocol.parse_header(b''))
        self.assertIsNone(protocol.parse_header(b'\x00' * (protocol.HEADER_SIZE - 1)))

    def test_compress_round_trip(self):
        data = b'abcabcabc' * 100
        compressed = protocol.compress_data(data)
        self.assertLess(len(compressed), len(data))
        self.assertEqual(protocol.decompress_data(compressed), data)

    def test_meta_round_trip(self):
        filename = 'example.txt'
        data = b'\x00\x01\x02payload\xff'
        packed = protocol.pack_with_meta(filename, data)
        unpacked_name, unpacked_data = protocol.unpack_with_meta(packed)
        self.assertEqual(unpacked_name, filename)
        self.assertEqual(unpacked_data, data)

    def test_long_non_ascii_name(self):
        filename = 'é' * 200  # 400 UTF-8 bytes
        data = b'content'
        packed = protocol.pack_with_meta(filename, data)

        name_len = packed[0]
        self.assertLessEqual(name_len, 255)
        name_bytes = packed[1:1 + name_len]
        # Must be valid UTF-8 (no split multi-byte character).
        self.assertEqual(name_bytes.decode('utf-8'), filename.encode('utf-8')[:name_len].decode('utf-8'))

        unpacked_name, unpacked_data = protocol.unpack_with_meta(packed)
        self.assertEqual(unpacked_name, 'é' * 127)
        self.assertEqual(unpacked_data, data)

    def test_chunk_data_reassembly(self):
        data = bytes(range(256)) * 20
        max_payload_size = 500
        chunks = list(protocol.chunk_data(data, max_payload_size))

        self.assertGreater(len(chunks), 1)
        reassembled = bytearray()
        expected_hash = protocol.calculate_file_hash(data)
        for i, (chunk, index, total_chunks) in enumerate(chunks):
            self.assertEqual(index, i)
            self.assertEqual(total_chunks, len(chunks))

            header = protocol.parse_header(chunk)
            self.assertIsNotNone(header)
            self.assertTrue(header.is_valid)
            self.assertEqual(header.file_hash, expected_hash)
            self.assertEqual(header.total_chunks, len(chunks))
            self.assertEqual(header.chunk_index, index)

            payload = chunk[protocol.HEADER_SIZE:]
            self.assertEqual(header.payload_len, len(payload))
            self.assertLessEqual(len(payload), max_payload_size)
            self.assertEqual(header.crc32, protocol.zlib.crc32(payload) & 0xFFFFFFFF)
            reassembled.extend(payload)

        self.assertEqual(bytes(reassembled), data)


if __name__ == '__main__':
    unittest.main()
