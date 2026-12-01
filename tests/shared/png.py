import struct

PNG_SIGNATURE = bytes([137, 80, 78, 71, 13, 10, 26, 10])


def png_size(data: bytes) -> tuple[int, int]:
    """Width and height from the IHDR chunk; fails if `data` is not a PNG."""
    assert data.startswith(PNG_SIGNATURE)
    width, height = struct.unpack(">II", data[16:24])
    return width, height
