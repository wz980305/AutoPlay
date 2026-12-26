"""A QR code for an address, without a library (review 2026-12-27).

For what the car's browser is the wrong place for: 「下载诊断记录」 saves a file, which a car has nowhere to put. The iPhone
beside the driver is on the AutoPlay hotspot anyway and can take it from there, given the address.

One kind of code only: ISO/IEC 18004, version 3 (29 x 29), error correction M, bytes. It holds 42 characters, more than an
address in the box's LAN has; code() gives None for a longer text.
"""
SIZE = 29
DATA, CHECK = 44, 26   # codewords: one block of 70
LONGEST = DATA - 2     # the kind of text (4 bits), its length (8) and the end (4)


def _remainder(data):
    """The error-correction codewords: Reed-Solomon over GF(256) with x^8 + x^4 + x^3 + x^2 + 1."""
    exp = [1]
    for _ in range(254):
        exp.append(exp[-1] << 1 ^ (0x11d if exp[-1] & 0x80 else 0))
    log = {value: power for power, value in enumerate(exp)}

    def times(a, b):
        return exp[(log[a] + log[b]) % 255] if a and b else 0
    generator = [1]
    for power in range(CHECK):
        generator = [times(a, exp[power]) ^ b for a, b in zip([0] + generator, generator + [0])]
    rest = [0] * CHECK
    for value in data:
        lead = value ^ rest.pop(0)
        rest.append(0)
        rest = [value ^ times(lead, factor) for value, factor in zip(rest, generator[1:])]
    return rest


def _frame():
    """What every such code has in common: {(row, column): dark}, with the places for the format bits held at False."""
    fixed = {(8, i): False for i in range(SIZE) if i < 9 or i >= SIZE - 8}
    fixed.update({(i, 8): False for i in range(SIZE) if i < 9 or i >= SIZE - 8})
    for i in range(8, SIZE - 8):
        fixed[6, i] = fixed[i, 6] = i % 2 == 0
    for top, left in ((0, 0), (0, SIZE - 7), (SIZE - 7, 0)):
        for row in range(-1, 8):
            for column in range(-1, 8):
                if 0 <= top + row < SIZE and 0 <= left + column < SIZE:
                    fixed[top + row, left + column] = max(abs(row - 3), abs(column - 3)) in (0, 1, 3)
    for row in range(-2, 3):
        for column in range(-2, 3):
            fixed[22 + row, 22 + column] = max(abs(row), abs(column)) != 1
    fixed[SIZE - 8, 8] = True
    return fixed


MASKS = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3,
         lambda r, c: (r // 2 + c // 3) % 2, lambda r, c: r * c % 2 + r * c % 3, lambda r, c: (r * c % 2 + r * c % 3) % 2,
         lambda r, c: ((r + c) % 2 + r * c % 3) % 2)


def code(text):
    """The code as SIZE rows of SIZE booleans (dark), or None for a text that does not fit."""
    text = text.encode()
    if len(text) > LONGEST:
        return None
    bits = f"0100{len(text):08b}" + "".join(f"{byte:08b}" for byte in text) + "0000"
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [0xec if i % 2 == 0 else 0x11 for i in range(DATA - len(data))]
    bits = "".join(f"{value:08b}" for value in data + _remainder(data)) + "0" * 7
    fixed, free, up = _frame(), [], True
    for right in (*range(SIZE - 1, 6, -2), 5, 3, 1):   # two columns at a time from the right, past the timing column
        for row in (range(SIZE - 1, -1, -1) if up else range(SIZE)):
            free += [(row, column) for column in (right, right - 1) if (row, column) not in fixed]
        up = not up

    def drawn(number):
        cells = {**fixed, **{place: (bit == "1") != (MASKS[number](*place) == 0) for place, bit in zip(free, bits)}}
        form = value = number   # error correction M is 00
        for _ in range(10):
            value = value << 1 ^ (0x537 if value >> 9 else 0)
        form = (form << 10 | value) ^ 0x5412
        row = [(8, i) for i in (0, 1, 2, 3, 4, 5, 7, 8)] + [(i, 8) for i in (7, 5, 4, 3, 2, 1, 0)]
        ends = [(SIZE - 1 - i, 8) for i in range(7)] + [(8, SIZE - 8 + i) for i in range(8)]
        for bit, places in enumerate(zip(row, ends)):
            for place in places:
                cells[place] = bool(form >> 14 - bit & 1)
        return [[cells[r, c] for c in range(SIZE)] for r in range(SIZE)]

    def crowded(rows):
        """Long runs and full squares, which a camera reads worst: the mask with the fewest is taken."""
        lines = ["".join("#" if dark else "." for dark in line) for line in [*rows, *zip(*rows)]]
        runs = sum(max(0, len(run) - 2) for line in lines for run in line.replace("#.", "# .").replace(".#", ". #").split() if len(run) >= 5)
        squares = sum(rows[r][c] == rows[r][c + 1] == rows[r + 1][c] == rows[r + 1][c + 1] for r in range(SIZE - 1) for c in range(SIZE - 1))
        return runs + 3 * squares
    return min((drawn(number) for number in range(8)), key=crowded)


def svg(text, label):
    """The code as an SVG picture with its quiet zone, dark on white in day and night; "" for a text that does not fit."""
    rows = code(text)
    if rows is None:
        return ""
    path = "".join(f"M{c + 4} {r + 4}h1v1h-1z" for r, row in enumerate(rows) for c, dark in enumerate(row) if dark)
    return (f'<svg class=qr viewBox="0 0 {SIZE + 8} {SIZE + 8}" role=img aria-label="{label}" shape-rendering="crispEdges">'
            f'<path fill="#fff" d="M0 0h{SIZE + 8}v{SIZE + 8}h-{SIZE + 8}z"/><path fill="#000" d="{path}"/></svg>')
