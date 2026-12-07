import random

# 3진수 매핑 ('11'은 보장 규칙 2에 의해 절대 등장하지 않음)
DIBIT_TO_TERNARY = {"00": 0, "01": 1, "10": 2}
TERNARY_TO_DIBIT = {0: "00", 1: "01", 2: "10"}

# 유효(홀수) / 더미(짝수) 3진수 쌍 목록
VALID_TERNARY_PAIRS = [(a, b) for a in range(3) for b in range(3) if (3 * a + b) % 2 == 1]
DUMMY_TERNARY_PAIRS = [(a, b) for a in range(3) for b in range(3) if (3 * a + b) % 2 == 0]


def gray_decode(g: int) -> int:
    n = 0
    while g:
        n ^= g
        g >>= 1
    return n


def apply_op(op: str, chunk4: str) -> str:
    """디코더용: 2비트 명령어를 4비트 청크에 정방향 적용"""
    if op == "00":    # NOP
        return chunk4
    elif op == "01":  # INVERT
        return "".join("1" if c == "0" else "0" for c in chunk4)
    elif op == "10":  # REVERSE
        return chunk4[::-1]
    elif op == "11":  # ROTL_1
        return chunk4[1:] + chunk4[0]
    raise ValueError(f"알 수 없는 2비트 명령어: {op}")


def invert_op(op: str, target4: str) -> str:
    """인코더용: 명령어 적용 후 target4가 나오도록 역연산"""
    if op == "00":    # NOP
        return target4
    elif op == "01":  # INVERT
        return "".join("1" if c == "0" else "0" for c in target4)
    elif op == "10":  # REVERSE
        return target4[::-1]
    elif op == "11":  # ROTL_1 역연산 -> ROTR_1
        return target4[-1] + target4[:-1]
    raise ValueError(f"알 수 없는 2비트 명령어: {op}")


def encode(data: bytes, dummy_ratio: float = 0.7, seed: int | None = None) -> str:
    """바이너리 데이터를 O0-VM v2.1 Hex 문자열로 인코딩한다."""
    rng = random.Random(seed)
    m = len(data)
    k = (8 * m + 4) // 5

    # 맨 첫 번째 비트가 항상 '1'이 되도록 첫 유효 프레임의 3비트 청크는 4~7(100~111)로 고정
    c_chunks = [rng.randint(4, 7)] + [rng.randint(0, 7) for _ in range(k - 1)]

    # 3비트 인접 쌍 그레이 코드 키 기준 역순열 배치
    keys = [gray_decode((c_chunks[i] << 3) | c_chunks[i + 1]) for i in range(m)]
    sorted_indices = sorted(range(m), key=lambda i: (keys[i], i))

    extracted_bytes = bytearray(m)
    for final_pos, extract_idx in enumerate(sorted_indices):
        extracted_bytes[extract_idx] = data[final_pos]

    # 5K 길이에 맞춰 랜덤 꼬리 비트 패딩
    raw_bits = "".join(f"{b:08b}" for b in extracted_bytes)
    pad_len = (5 * k) - len(raw_bits)
    padded_bits = raw_bits + "".join(rng.choice("01") for _ in range(pad_len))

    # 유효 프레임 조립
    valid_frames: list[str] = []
    for idx in range(k):
        chunk3 = f"{c_chunks[idx]:03b}"
        chunk5 = padded_bits[idx * 5 : (idx + 1) * 5]

        a, b = rng.choice(VALID_TERNARY_PAIRS)
        target4 = TERNARY_TO_DIBIT[a] + TERNARY_TO_DIBIT[b]
        op2 = rng.choice(["00", "01", "10", "11"])
        raw4 = invert_op(op2, target4)

        valid_frames.append(chunk3 + chunk5 + op2 + raw4)

    # 더미 프레임 조립
    num_dummies = max(1 if k == 0 else 0, int(k * dummy_ratio))
    dummy_frames: list[str] = []
    for _ in range(num_dummies):
        chunk3 = "".join(rng.choice("01") for _ in range(3))
        chunk5 = "".join(rng.choice("01") for _ in range(5))

        a, b = rng.choice(DUMMY_TERNARY_PAIRS)
        target4 = TERNARY_TO_DIBIT[a] + TERNARY_TO_DIBIT[b]
        op2 = rng.choice(["00", "01", "10", "11"])
        raw4 = invert_op(op2, target4)

        dummy_frames.append(chunk3 + chunk5 + op2 + raw4)

    # 유효 프레임 0번이 반드시 맨 앞에 오도록 더미 프레임은 슬롯 2 이후에만 삽입
    tagged = [(i * 2 + 1, f) for i, f in enumerate(valid_frames)]
    for f in dummy_frames:
        tagged.append((rng.randint(2, len(valid_frames) * 2), f))
    tagged.sort(key=lambda x: x[0])

    bitstream = "".join(f for _, f in tagged)
    assert bitstream[0] == "1"

    # 전체 비트열을 하나의 이진수로 취급해 16진수(Hex)로 변환
    return hex(int(bitstream, 2))[2:]


def decode(hex_str: str) -> bytes:
    """Hex 문자열을 디코딩해 원본 바이너리 데이터를 복원한다."""
    cleaned = hex_str.strip().removeprefix("0x").removeprefix("0X")
    if not cleaned:
        raise ValueError("빈 입력입니다.")

    # 첫 비트가 항상 '1'이므로 bin()[2:]만으로 정확한 전체 비트 길이 복원
    bitstream = bin(int(cleaned, 16))[2:]

    if len(bitstream) % 14 != 0:
        raise ValueError(f"프로토콜 위반: 비트 길이({len(bitstream)})가 14의 배수가 아닙니다.")

    valid_3bits: list[str] = []
    valid_5bits: list[str] = []

    for offset in range(0, len(bitstream), 14):
        frame = bitstream[offset : offset + 14]
        chunk3 = frame[0:3]
        chunk5 = frame[3:8]
        op2 = frame[8:10]
        raw4 = frame[10:14]

        mod4 = apply_op(op2, raw4)
        hi, lo = mod4[0:2], mod4[2:4]
        if hi == "11" or lo == "11":
            raise ValueError(f"보장 규칙 위반: 변형된 4비트 청크에서 '11' 발견 ({mod4})")

        v = 3 * DIBIT_TO_TERNARY[hi] + DIBIT_TO_TERNARY[lo]
        if v % 2 == 1:
            valid_3bits.append(chunk3)
            valid_5bits.append(chunk5)

    payload_bits = "".join(valid_5bits)
    dibits = [payload_bits[i : i + 2] for i in range(0, len(payload_bits) - 1, 2)]
    m = len(dibits) // 4
    dibits = dibits[: m * 4]

    extracted_bytes = [
        int("".join(dibits[i : i + 4]), 2) for i in range(0, len(dibits), 4)
    ]

    c_vals = [int(chunk, 2) for chunk in valid_3bits]
    paired = []
    for i in range(m):
        key = gray_decode((c_vals[i] << 3) | c_vals[i + 1])
        paired.append((key, i, extracted_bytes[i]))

    paired.sort(key=lambda item: (item[0], item[1]))
    return bytes(item[2] for item in paired)


if __name__ == "__main__":
    msg = "가나다라마바asrtasrtarsybd387529875".encode("utf-8")
    cipher_hex = encode(msg, dummy_ratio=0.7, seed=48)

    output_path = "encoded_challenge_48.txt"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(cipher_hex)

    with open(output_path, "r", encoding="utf-8") as f:
        loaded_hex = f.read()

    decoded_msg = decode(loaded_hex)
    assert decoded_msg == msg

    print(f"[저장 완료] {output_path} ({len(cipher_hex)}자)")
    print(f"[헥스 출력] {cipher_hex}")
    print(f"[복원 검증] {decoded_msg.decode('utf-8')}")