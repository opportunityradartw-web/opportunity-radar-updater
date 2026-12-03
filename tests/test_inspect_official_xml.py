"""Offline regression checks for a candidate parser, no network or publication."""
import unittest
from inspect_official_xml import _parse_rows, ProfileError


class XMLShapeTests(unittest.TestCase):
    def test_direct_records(self):
        self.assertEqual(_parse_rows(b'<R><A><X>1</X></A><A><X>2</X></A></R>'),
                         ('R', 'A', [{'X': ['1']}, {'X': ['2']}], ['X']))

    def test_single_record(self):
        self.assertEqual(_parse_rows(b'<R><A><X>1</X></A></R>')[2], [{'X': ['1']}])

    def test_wrapped_records(self):
        self.assertEqual(len(_parse_rows(b'<R><W><A><X>1</X></A><A><X>2</X></A></W></R>')[2]), 2)

    def test_empty_record_rejected(self):
        with self.assertRaises(ProfileError):
            _parse_rows(b'<R><A><X>1</X></A><A/></R>')

    def test_unexpected_leaf_rejected(self):
        with self.assertRaises(ProfileError):
            _parse_rows(b'<R><A><X>1</X></A><B>metadata</B></R>')

    def test_mixed_record_tags_rejected(self):
        with self.assertRaises(ProfileError):
            _parse_rows(b'<R><A><X>1</X></A><B><X>2</X></B></R>')

    def test_nested_field_rejected(self):
        with self.assertRaises(ProfileError):
            _parse_rows(b'<R><A><X><B>1</B></X><Y>2</Y></A></R>')

    def test_wrapped_empty_record_rejected(self):
        with self.assertRaises(ProfileError):
            _parse_rows(b'<R><W><A><X>1</X></A><A/></W></R>')

    def test_namespaces_preserved_behavior(self):
        self.assertEqual(_parse_rows(b'<R xmlns="urn:test"><A><X>1</X></A></R>')[2], [{'X': ['1']}])

    def test_dtd_rejected(self):
        with self.assertRaises(ProfileError):
            _parse_rows(b'<!DOCTYPE R><R/>')

    def test_malformed_rejected(self):
        with self.assertRaises(ProfileError):
            _parse_rows(b'<R>')

    def test_empty_root_remains_empty(self):
        self.assertEqual(_parse_rows(b'<R/>')[2], [])
