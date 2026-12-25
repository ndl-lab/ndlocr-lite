import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ocr import RecogLine, _split_line_image, process_cascade


class FakeRecognizer:
    """渡された行画像の長辺に応じて、決めておいた文字列を返す。"""

    def __init__(self, text_by_length):
        self.text_by_length = text_by_length
        self.calls = []

    def read(self, img):
        length = max(img.shape[:2])
        self.calls.append(length)
        text = self.text_by_length
        return text(length) if callable(text) else text


def make_line(char_count, vertical=False, blank=()):
    """1文字20pxの縞模様で、char_count文字分の行画像を作る。blankは空白にする文字位置。"""
    img = np.full((20, char_count * 20, 3), 255, dtype=np.uint8)
    for i in range(char_count):
        if i not in blank:
            img[4:16, i * 20 + 4:i * 20 + 16] = 0
    return np.ascontiguousarray(img.transpose(1, 0, 2)) if vertical else img


def run(img, pred_char_cnt, text30="", text50="", text100=""):
    recognizers = [FakeRecognizer(t) for t in (text30, text50, text100)]
    result = process_cascade([RecogLine(img, 0, pred_char_cnt)], *recognizers)
    return result[0], recognizers[2].calls


class DroppedTextRereadTests(unittest.TestCase):
    def test_line_with_expected_length_is_not_reread(self):
        text, calls = run(make_line(40), 2, text50="あ" * 38)
        self.assertEqual(text, "あ" * 38)
        self.assertEqual(calls, [])

    def test_short_result_is_reread_with_the_100_char_model(self):
        for vertical in (False, True):
            with self.subTest(vertical=vertical):
                text, calls = run(make_line(40, vertical), 2, text50="あ" * 15, text100="あ" * 8 + "い" * 25 + "あ" * 7)
                self.assertEqual(text, "あ" * 8 + "い" * 25 + "あ" * 7)
                self.assertEqual(calls, [800])

    def test_line_is_split_when_the_100_char_model_also_drops_text(self):
        for vertical in (False, True):
            with self.subTest(vertical=vertical):
                text, calls = run(
                    make_line(60, vertical), 1,
                    text100=lambda length: "あ" * 20 if length == 1200 else "あ" * 10 + "い" * 20)
                self.assertEqual(text, ("あ" * 10 + "い" * 20) * 2)
                # 行全体は1回だけ読み、あとは2分割した画像を読む。
                self.assertEqual(calls[0], 1200)
                self.assertEqual(len(calls), 3)
                self.assertEqual(sum(calls[1:]), 1200)

    def test_original_result_is_kept_unless_dropped_text_is_recovered(self):
        # 短くなる / 別の文字列になる(繰り返し) / わずかに増えるだけ / 長すぎる
        for reread in ("あ" * 5, "0" * 60, "あ" * 10 + "、", "あ" * 100):
            with self.subTest(reread=reread):
                text, _ = run(make_line(30), 3, text30="あ" * 10,
                              text100=lambda length: reread if length == 600 else "")
                self.assertEqual(text, "あ" * 10)

    def test_widely_spaced_line_is_not_reread(self):
        blank = [i for i in range(40) if i % 4]
        text, calls = run(make_line(40, blank=blank), 3, text30="あ" * 10)
        self.assertEqual(text, "あ" * 10)
        self.assertEqual(calls, [])

    def test_split_position_avoids_characters_even_with_an_underline(self):
        img = make_line(41)
        img[18:19] = 0
        first, second = _split_line_image(img)
        self.assertEqual(first.shape[1] + second.shape[1], img.shape[1])
        self.assertTrue((first[4:16, -1] == 255).all())

    def test_order_of_lines_is_kept(self):
        lines = [RecogLine(make_line(40), 0, 2), RecogLine(make_line(12), 1, 3), RecogLine(make_line(40), 2, 2)]
        result = process_cascade(
            lines, FakeRecognizer("う" * 12), FakeRecognizer("あ" * 15), FakeRecognizer("あ" * 40))
        self.assertEqual(result, ["あ" * 40, "う" * 12, "あ" * 40])

    def test_blank_and_empty_images_are_accepted(self):
        for img in (np.full((20, 800, 3), 255, dtype=np.uint8), np.zeros((0, 10, 3), dtype=np.uint8)):
            with self.subTest(shape=img.shape):
                self.assertEqual(run(img, 3)[0], "")


if __name__ == "__main__":
    unittest.main()
