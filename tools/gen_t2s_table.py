"""从 OpenCC 的字表生成 ok/third_party/opencc_t2s.py(没装 opencc 时 OCR 繁转简用的内置字表)。

用法(coco-ww 根目录):
    python\\python.exe -X utf8 tools\\gen_t2s_table.py <OpenCC 的 data/dictionary 目录> [OpenCC 提交号]

只用 TSCharacters.txt(逐字)和 TSPhrases.txt(词组)。一个字/词有几个简体写法时取第一个, 和 OpenCC 默认一样。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'ok', 'third_party', 'opencc_t2s.py')
LINE_PAIRS = 60  # 字表每行放几对


def read_dictionary(path):
    entries = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.rstrip('\r\n')
            if not line or line.startswith('#'):
                continue
            key, values = line.split('\t', 1)
            entries.append((key, values.split(' ')[0]))
    return entries


def build(folder, commit):
    chars = [(k, v) for k, v in read_dictionary(os.path.join(folder, 'TSCharacters.txt')) if k != v]
    for k, v in chars:
        if len(k) != 1 or len(v) != 1:
            raise ValueError(f'TSCharacters 里不是一对一的字: {k} {v}')
    phrases = [(k, v) for k, v in read_dictionary(os.path.join(folder, 'TSPhrases.txt')) if k != v]
    for k, v in phrases:
        if ' ' in k or ' ' in v or '\n' in k + v:
            raise ValueError(f'TSPhrases 里有空白: {k!r} {v!r}')

    pair_text = ''.join(k + v for k, v in chars)
    step = LINE_PAIRS * 2
    char_lines = [f"    '{pair_text[i:i + step]}'" for i in range(0, len(pair_text), step)]
    phrase_lines = [f'{k} {v}' for k, v in phrases]
    source = f'''"""繁体转简体的内置字表: 没装 opencc 时 OCR 的繁转简用它(ok/task/task.py 的 fix_texts)。

数据来自 OpenCC https://github.com/BYVoid/OpenCC 的 data/dictionary/TSCharacters.txt 和 TSPhrases.txt
(提交 {commit}), Apache-2.0, 许可全文见同目录 opencc_LICENSE.txt。
一个字/词有几个简体写法时取第一个(和 OpenCC 默认一样); 先按最长的词组换, 没有词组的逐字换。
由 tools/gen_t2s_table.py 生成, 别手改。
"""

# 繁简两两一对: 「萬万與与…」
_CHAR_PAIRS = (
{chr(10).join(char_lines)}
)

# 一行一个「繁体词 简体词」
_PHRASE_LINES = """
{chr(10).join(phrase_lines)}
"""

_CHARS = dict(zip(_CHAR_PAIRS[0::2], _CHAR_PAIRS[1::2]))
_PHRASES = dict(line.split(' ') for line in _PHRASE_LINES.split('\\n') if line)
_PHRASE_STARTS = frozenset(key[0] for key in _PHRASES)
_PHRASE_MAX = max(len(key) for key in _PHRASES)


def convert(text):
    """繁体转简体; 简体字、标点、数字、其他文字原样留着。"""
    if not text:
        return text
    out = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in _PHRASE_STARTS:
            for size in range(min(_PHRASE_MAX, n - i), 1, -1):
                hit = _PHRASES.get(text[i:i + size])
                if hit is not None:
                    out.append(hit)
                    i += size
                    break
            else:
                out.append(_CHARS.get(ch, ch))
                i += 1
        else:
            out.append(_CHARS.get(ch, ch))
            i += 1
    return ''.join(out)
'''
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(source)
    return len(chars), len(phrases)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    counts = build(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'unknown')
    print(f'写好 {OUT}: {counts[0]} 个字, {counts[1]} 个词组')
