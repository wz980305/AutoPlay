"""The box page's QR code (qr.py), read back the way ISO/IEC 18004 says a reader does, by code that shares nothing with it."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/onecloud"))
import qr


def read(rows):
    """(the text, whether every codeword checks out) of a version 3-M code."""
    size = len(rows)
    first = [rows[8][c] for c in (0, 1, 2, 3, 4, 5, 7, 8)] + [rows[r][8] for r in (7, 5, 4, 3, 2, 1, 0)]
    second = [rows[size - 1 - i][8] for i in range(7)] + [rows[8][size - 8 + i] for i in range(8)]
    assert first == second, "the two copies of the format differ"
    form = int("".join("1" if bit else "0" for bit in first), 2) ^ 0b101010000010010
    assert form >> 13 == 0, "error correction M"
    mask = {0: lambda i, j: (i + j) % 2 == 0, 1: lambda i, j: i % 2 == 0, 2: lambda i, j: j % 3 == 0, 3: lambda i, j: (i + j) % 3 == 0,
            4: lambda i, j: (i // 2 + j // 3) % 2 == 0, 5: lambda i, j: (i * j) % 2 + (i * j) % 3 == 0,
            6: lambda i, j: ((i * j) % 2 + (i * j) % 3) % 2 == 0, 7: lambda i, j: ((i + j) % 2 + (i * j) % 3) % 2 == 0}[form >> 10 & 7]

    def function(i, j):
        return (i < 9 and j < 9) or (i < 9 and j >= size - 8) or (i >= size - 8 and j < 9) or i == 6 or j == 6 or (abs(i - 22) < 3 and abs(j - 22) < 3)
    bits, j, upwards = [], size - 1, True
    while j > 0:
        j -= j == 6
        for step in range(size):
            i = size - 1 - step if upwards else step
            bits += [rows[i][k] != mask(i, k) for k in (j, j - 1) if not function(i, k)]
        upwards, j = not upwards, j - 2
    words = [int("".join("1" if bit else "0" for bit in bits[n:n + 8]), 2) for n in range(0, 560, 8)]

    def times(a, b):
        product = 0
        while b:
            product ^= a if b & 1 else 0
            a, b = a << 1 ^ (0x11d if a & 0x80 else 0), b >> 1
        return product
    whole, root = True, 1
    for _ in range(26):   # the block is a multiple of the generator: zero at each of its 26 roots
        value = 0
        for word in words:
            value = times(value, root) ^ word
        whole, root = whole and value == 0, times(root, 2)
    text = "".join(f"{word:08b}" for word in words[:44])
    assert text[:4] == "0100", "bytes"
    length = int(text[4:12], 2)
    return bytes(int(text[12 + 8 * n:20 + 8 * n], 2) for n in range(length)).decode(), whole


class CodeTests(unittest.TestCase):
    def test_a_reader_gets_the_address(self):
        for text in ("http://100.96.0.1:18080/diag.txt", "http://192.168.100.100:18080/diag.txt", "a", "", "x" * 42):
            self.assertEqual(read(qr.code(text)), (text, True))

    def test_what_a_camera_looks_for(self):
        rows = qr.code("http://100.96.0.1:18080/diag.txt")
        self.assertEqual((len(rows), {len(row) for row in rows}), (29, {29}))
        eye = ["#######", "#.....#", "#.###.#", "#.###.#", "#.###.#", "#.....#", "#######"]
        for top, left in ((0, 0), (0, 22), (22, 0)):
            self.assertEqual(["".join("#" if rows[top + r][left + c] else "." for c in range(7)) for r in range(7)], eye)
        dark = sum(map(sum, rows)) / 29 ** 2
        self.assertTrue(0.4 < dark < 0.6, dark)

    def test_the_picture(self):
        picture = qr.svg("http://100.96.0.1:18080/diag.txt", "二维码")
        self.assertIn('viewBox="0 0 37 37"', picture, "four modules of white around it")
        self.assertIn('aria-label="二维码"', picture)
        self.assertEqual((qr.code("x" * 43), qr.svg("x" * 43, "y")), (None, ""))


if __name__ == "__main__":
    unittest.main()
