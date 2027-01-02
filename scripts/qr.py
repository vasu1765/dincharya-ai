"""A QR code for the terminal, without another package: bytes, error correction L, versions 5 to 10 (at most 271 bytes)."""

# version: (code words, those for correction in each block, blocks, middle of the small squares)
SIZES = {5: (134, 26, 1, (6, 30)), 6: (172, 18, 2, (6, 34)), 7: (196, 20, 2, (6, 22, 38)), 8: (242, 24, 2, (6, 24, 42)),
         9: (292, 30, 2, (6, 26, 46)), 10: (346, 18, 4, (6, 28, 50))}


def product(a, b):
    """In the field of 256 elements that QR codes use."""
    result = 0
    for bit in range(7, -1, -1):
        result = (result << 1) ^ ((result >> 7) * 0x11D) ^ (a if b >> bit & 1 else 0)
    return result


def correction(data, many):
    factors, root = [0] * (many - 1) + [1], 1
    for _ in range(many):
        for i in range(many):
            factors[i] = product(factors[i], root) ^ (factors[i + 1] if i + 1 < many else 0)
        root = product(root, 2)
    rest = [0] * many
    for byte in data:
        first = byte ^ rest.pop(0)
        rest.append(0)
        rest = [r ^ product(f, first) for r, f in zip(rest, factors)]
    return rest


def words(data, version):
    """The bytes with their length, filled up, cut into blocks, each with its correction, and interleaved."""
    total, many, blocks, _ = SIZES[version]
    room = total - many * blocks
    bits = "0100" + format(len(data), "016b" if version > 9 else "08b") + "".join(format(byte, "08b") for byte in data)
    bits += "0" * min(4, room * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    full = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    full += [0xEC if i % 2 == 0 else 0x11 for i in range(room - len(full))]
    parts, at = [], 0
    for block in range(blocks):
        size = room // blocks + (block >= blocks - room % blocks)
        parts.append(full[at:at + size])
        at += size
    checks = [correction(part, many) for part in parts]
    return [part[i] for i in range(max(map(len, parts))) for part in parts if i < len(part)] + [check[i] for i in range(many) for check in checks]


def remainder(value, divisor, length):
    rest = value << length
    while rest.bit_length() > length:
        rest ^= divisor << rest.bit_length() - length - 1
    return value << length | rest


def squares(text):
    """Rows of True for dark."""
    data = text.encode()
    version = next((v for v, (total, many, blocks, _) in SIZES.items() if len(data) + (3 if v > 9 else 2) <= total - many * blocks), None)
    if version is None:
        raise ValueError("too long for this QR code")
    size, middles = version * 4 + 17, SIZES[version][3]
    dark = [[None] * size for _ in range(size)]                # None: room for data

    def put(x, y, value):
        if 0 <= x < size and 0 <= y < size:
            dark[y][x] = bool(value)
    for i in range(size):
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                put(cx + dx, cy + dy, max(abs(dx), abs(dy)) not in (2, 4))
    for cy in middles:
        for cx in middles:
            if (cx, cy) not in ((6, 6), (6, size - 7), (size - 7, 6)):
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        put(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)
    form = remainder(0b01000, 0x537, 10) ^ 0x5412               # correction L, mask 0
    for i in range(15):
        bit = form >> i & 1
        if i < 8:
            put(8, i + (i > 5), bit)
            put(size - 1 - i, 8, bit)
        else:
            put(7 if i == 8 else 14 - i, 8, bit)
            put(8, size - 15 + i, bit)
    put(8, size - 8, 1)
    if version > 6:
        number = remainder(version, 0x1F25, 12)
        for i in range(18):
            put(size - 11 + i % 3, i // 3, number >> i & 1)
            put(i // 3, size - 11 + i % 3, number >> i & 1)
    stream = iter("".join(format(word, "08b") for word in words(data, version)))
    column, up = size - 1, True
    while column > 0:
        if column == 6:
            column -= 1
        for step in range(size):
            y = size - 1 - step if up else step
            for x in (column, column - 1):
                if dark[y][x] is None:
                    dark[y][x] = (next(stream, "0") == "1") ^ ((x + y) % 2 == 0)
        column, up = column - 2, not up
    return dark


def lines(text):
    """For a terminal: two rows in one line, always black on white, with the white edge that a camera needs."""
    rows = squares(text)
    size = len(rows) + 8
    rows = [[False] * size] * 4 + [[False] * 4 + row + [False] * 4 for row in rows] + [[False] * size] * 4
    rows += [[False] * size] * (len(rows) % 2)
    sign = {(False, False): " ", (True, True): "\u2588", (True, False): "\u2580", (False, True): "\u2584"}
    return ["\x1b[30;107m" + "".join(sign[pair] for pair in zip(*two)) + "\x1b[0m" for two in zip(rows[::2], rows[1::2])]
