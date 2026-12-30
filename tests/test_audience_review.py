"""Offline review of synthetic cumulative snapshots only."""
import contextlib
import csv
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audience_review as review


class AudienceReviewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.csv = Path(folder.name) / "test.csv"

    def write(self, rows, header=review.HEADER, encoding="utf-8-sig"):
        with self.csv.open("w", encoding=encoding, newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)

    @staticmethod
    def row(uid="009876543210987654321", when="2026-12-30 08:00", plays="1,000", shares="3",
            account="漫说NBA"):
        return [account, uid, "复盘,一", "2026-12-29 08:00", when, plays, shares, "46％", "0.2", "A"]

    def test_ids_accounts_windows_and_duplicates(self):
        self.write([self.row(when="2026-12-30 08:45", shares="9"), self.row(),
                    self.row(when="2027-01-01 07:00"), self.row(account="AI财知道"),
                    self.row(when="2026-12-30 09:00"), self.row(when="2027-01-01 09:00")])
        data, skipped, duplicates = review.collect([self.csv])
        self.assertEqual((len(data), skipped, duplicates), (3, 2, 1))
        s = data["漫说NBA", "009876543210987654321", 24]
        self.assertEqual((s.shares, s.retention, s.completion, s.group), (3, .46, .2, "A"))

    def test_missing_zero_and_gb18030(self):
        self.write([self.row("a", plays="0")[:7], self.row("b", shares="")[:7],
                    self.row("c", shares="0")[:7], self.row("d", plays="--")[:7]],
                   review.HEADER[:7], "gb18030")
        data, _, _ = review.collect([self.csv])
        self.assertEqual([r.per_thousand for r in data.values()], [None, None, 0, None])
        self.assertIsNone(data["漫说NBA", "a", 24].retention)

    def test_report_excludes_missing_denominator_pairs(self):
        self.write([self.row("a", plays=100, shares=2), self.row("b", plays=900, shares=0),
                    self.row("c", plays=9000, shares="")])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            review.report([self.csv])
        self.assertIn("分享次数中位数 10.00", out.getvalue())
        self.assertIn("每千次播放分享 2.00 次", out.getvalue())
        self.assertIn("复盘,一", out.getvalue())
        self.assertIn("分享 缺失", out.getvalue())

    def test_reject_people_counts_and_malformed_records(self):
        self.write([self.row()], ["分享人数" if x == "分享次数" else x for x in review.HEADER])
        with self.assertRaisesRegex(ValueError, "分享人数"):
            review.collect([self.csv])
        for row in [self.row(when="2026/12/29 07:10"), self.row(uid="1.12345E+18"), self.row(shares=-1)]:
            self.write([row])
            with self.assertRaisesRegex(ValueError, "第 2 行"):
                review.collect([self.csv])

    def test_duplicate_import_and_conflict(self):
        self.write([self.row(when="2026-12-30T00:00:00Z")])
        data, _, duplicates = review.collect([self.csv, self.csv])
        self.assertEqual((len(data), duplicates), (1, 1))
        self.write([self.row(), self.row(shares=1)])
        with self.assertRaisesRegex(ValueError, "冲突"):
            review.collect([self.csv])

    def test_template_has_only_header_and_never_overwrites(self):
        with patch.object(sys, "argv", ["review", "--template", str(self.csv)]):
            review.main()
            self.assertEqual(self.csv.read_text(encoding="utf-8-sig").splitlines(), [",".join(review.HEADER)])
            self.csv.write_text("keep", encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                review.main()
            self.assertEqual(self.csv.read_text(encoding="utf-8"), "keep")
