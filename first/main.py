import random

# 기본 심볼 매핑
BIT_TO_SYM = {"0": "0", "1": "O"}
SYM_TO_BIT = {"0": "0", "O": "1"}

# 3진수 매핑 ('OO'는 보장 규칙 2에 의해 절대 등장하지 않음)
DIBIT_TO_TERNARY = {"00": 0, "0O": 1, "O0": 2}
TERNARY_TO_DIBIT = {0: "00", 1: "0O", 2: "O0"}

# 미리 계산해 둔 유효(홀수) / 더미(짝수) 3진수 쌍 목록
VALID_TERNARY_PAIRS = [(a, b) for a in range(3) for b in range(3) if (3 * a + b) % 2 == 1]
DUMMY_TERNARY_PAIRS = [(a, b) for a in range(3) for b in range(3) if (3 * a + b) % 2 == 0]


def gray_encode(n: int) -> int:
    return n ^ (n >> 1)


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
    elif op == "0O":  # INVERT
        return "".join("O" if c == "0" else "0" for c in chunk4)
    elif op == "O0":  # REVERSE
        return chunk4[::-1]
    elif op == "OO":  # ROTL_1
        return chunk4[1:] + chunk4[0]
    raise ValueError(f"알 수 없는 2비트 명령어: {op}")


def invert_op(op: str, target4: str) -> str:
    """인코더용: 명령어 적용 후 target4가 나오도록 역연산"""
    if op == "00":    # NOP
        return target4
    elif op == "0O":  # INVERT (자기 역원)
        return "".join("O" if c == "0" else "0" for c in target4)
    elif op == "O0":  # REVERSE (자기 역원)
        return target4[::-1]
    elif op == "OO":  # ROTL_1의 역연산 -> ROTR_1
        return target4[-1] + target4[:-1]
    raise ValueError(f"알 수 없는 2비트 명령어: {op}")


def encode(data: bytes, dummy_ratio: float = 0.5, seed: int | None = None) -> str:
    """임의의 바이너리 데이터를 O0-VM v2.0 문자열로 인코딩한다."""
    rng = random.Random(seed)
    m = len(data)

    # 1. 필요한 최소 유효 프레임 수 K = ceil(8M / 5)
    k = (8 * m + 4) // 5

    # 2. 유효 프레임들의 3비트 청크(C_0 ~ C_{K-1})를 먼저 랜덤 생성
    c_chunks = [rng.randint(0, 7) for _ in range(k)]

    # 3. 인접 쌍 (C_i, C_{i+1})의 6비트 그레이 코드로 정렬 키 P_i 계산 후 역순열 배치
    keys = [gray_decode((c_chunks[i] << 3) | c_chunks[i + 1]) for i in range(m)]
    sorted_indices = sorted(range(m), key=lambda i: (keys[i], i))

    extracted_bytes = bytearray(m)
    for final_pos, extract_idx in enumerate(sorted_indices):
        extracted_bytes[extract_idx] = data[final_pos]

    # 4. M바이트를 비트열로 풀고, 5K 길이가 되도록 꼬리에 랜덤 패딩 비트 추가
    raw_bits = "".join(f"{b:08b}" for b in extracted_bytes)
    pad_len = (5 * k) - len(raw_bits)
    padded_bits = raw_bits + "".join(rng.choice("01") for _ in range(pad_len))

    # 5. 유효 프레임 조립
    valid_frames: list[str] = []
    for idx in range(k):
        chunk3 = "".join(BIT_TO_SYM[b] for b in f"{c_chunks[idx]:03b}")
        chunk5 = "".join(BIT_TO_SYM[b] for b in padded_bits[idx * 5 : (idx + 1) * 5])

        a, b = rng.choice(VALID_TERNARY_PAIRS)
        target4 = TERNARY_TO_DIBIT[a] + TERNARY_TO_DIBIT[b]
        op2 = rng.choice(["00", "0O", "O0", "OO"])
        raw4 = invert_op(op2, target4)

        valid_frames.append(chunk3 + chunk5 + op2 + raw4)

    # 6. 더미 프레임 생성 (V가 짝수인 프레임)
    num_dummies = max(1 if k == 0 else 0, int(k * dummy_ratio))
    dummy_frames: list[str] = []
    for _ in range(num_dummies):
        chunk3 = "".join(rng.choice("0O") for _ in range(3))
        chunk5 = "".join(rng.choice("0O") for _ in range(5))

        a, b = rng.choice(DUMMY_TERNARY_PAIRS)
        target4 = TERNARY_TO_DIBIT[a] + TERNARY_TO_DIBIT[b]
        op2 = rng.choice(["00", "0O", "O0", "OO"])
        raw4 = invert_op(op2, target4)

        dummy_frames.append(chunk3 + chunk5 + op2 + raw4)

    # 7. 유효 프레임의 상대 순서는 유지한 채 더미 프레임을 사이사이에 무작위 삽입
    tagged = [(i * 2 + 1, f) for i, f in enumerate(valid_frames)]
    for f in dummy_frames:
        tagged.append((rng.randint(0, len(valid_frames) * 2), f))
    tagged.sort(key=lambda x: x[0])

    return "".join(f for _, f in tagged)


def decode(encoded: str) -> bytes:
    """문자열을 디코딩해 원본 바이너리 데이터를 복원한다."""
    if any(ch not in ("0", "O") for ch in encoded):
        raise ValueError("프로토콜 위반: '0'과 'O' 이외의 문자가 포함되어 있습니다.")
    if len(encoded) % 14 != 0:
        raise ValueError("프로토콜 위반: 전체 길이가 14의 배수가 아닙니다.")

    valid_3bits: list[str] = []
    valid_5bits: list[str] = []

    # 단계 1 ~ 3: 14심볼 프레임 슬라이싱 -> 2비트 명령어 실행 -> 4비트 3진수 필터링
    for offset in range(0, len(encoded), 14):
        frame = encoded[offset : offset + 14]
        chunk3 = frame[0:3]
        chunk5 = frame[3:8]
        op2 = frame[8:10]
        raw4 = frame[10:14]

        # 단계 2: 2비트 명령어로 4비트 청크 변형
        mod4 = apply_op(op2, raw4)

        # 단계 3: 보장 규칙 2('OO' 부재) 검증 및 3진수 홀짝 판별
        hi, lo = mod4[0:2], mod4[2:4]
        if hi == "OO" or lo == "OO":
            raise ValueError(f"보장 규칙 위반: 변형된 4비트 청크에서 'OO' 발견 ({mod4})")

        v = 3 * DIBIT_TO_TERNARY[hi] + DIBIT_TO_TERNARY[lo]
        if v % 2 == 1:  # 홀수만 유효 프레임으로 통과
            valid_3bits.append(chunk3)
            valid_5bits.append(chunk5)

    # 단계 4-①: 5비트 스트림 -> 2비트 분할 -> 1바이트 조립 (남는 테일 폐기)
    bitstream = "".join(SYM_TO_BIT[c] for chunk in valid_5bits for c in chunk)
    dibits = [bitstream[i : i + 2] for i in range(0, len(bitstream) - 1, 2)]
    m = len(dibits) // 4
    dibits = dibits[: m * 4]  # 1바이트를 채우지 못하는 잔여 2비트 조각 폐기

    extracted_bytes = [
        int("".join(dibits[i : i + 4]), 2) for i in range(0, len(dibits), 4)
    ]

    # 단계 4-②: 3비트 인접 쌍 그레이 코드로 정렬 키 복원 후 바이트 재배열
    c_vals = [int("".join(SYM_TO_BIT[c] for c in chunk), 2) for chunk in valid_3bits]
    paired = []
    for i in range(m):
        key = gray_decode((c_vals[i] << 3) | c_vals[i + 1])
        paired.append((key, i, extracted_bytes[i]))

    paired.sort(key=lambda item: (item[0], item[1]))
    return bytes(item[2] for item in paired)


def save_encoded_file(filepath: str, encoded_str: str) -> None:
    """인코딩된 문자열을 텍스트 파일로 저장한다."""
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(encoded_str)
    print(f"[저장 완료]: '{filepath}' ({len(encoded_str)}자)")


def load_encoded_file(filepath: str) -> str:
    """파일에서 인코딩된 문자열을 읽어온다."""
    with open(filepath, "r", encoding="utf-8") as f:
        return f.read().strip()


if __name__ == "__main__":
    # 테스트 1: 한글 + 영문 + 특수문자 UTF-8 바이너리 인코딩 후 파일 저장
    msg = "가나다라마바asrtasrtarsybd387529875".encode("utf-8")
    cipher = encode(msg, dummy_ratio=0.7, seed=48)

    output_filename = "encoded.txt"
    save_encoded_file(output_filename, cipher)

    # 저장된 파일을 다시 읽어와 디코딩 검증
    loaded_cipher = load_encoded_file(output_filename)
    decoded_bytes = decode(loaded_cipher)
    assert decoded_bytes == msg
    print("[파일 로드 및 디코딩 성공]:", decoded_bytes.decode("utf-8"))

    # 테스트 2: 임의의 생(Raw) 바이너리 데이터 (0x00, 0xFF 포함)
    raw_bin = bytes(range(256))
    assert decode(encode(raw_bin, dummy_ratio=1.0, seed=999)) == raw_bin
    print("[256바이트 풀 바이너리 라운드트립 검증 완료]")