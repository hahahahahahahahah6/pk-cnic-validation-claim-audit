import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from pk_cnic_validation_claim_audit.audit import audit, claims, evidence, prose
from pk_cnic_validation_claim_audit.phrases import CNICVALIDATION, NOCNICVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((CNICVALIDATION, 50), (NOCNICVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NOCNICVALIDATION:
            self.assertTrue(any(p in phrase for p in CNICVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in CNICVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate CNIC; verify CNIC number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate cnic\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.pk.cnic\nstdnum.pk.cnic.validate(x)', 'from stdnum.pk import cnic as card\ncard.is_valid(x)', 'from stdnum.pk.cnic import validate as check\ncheck(x)', 'from custom import is_valid_cnic\nis_valid_cnic(x)', 'obj.check_computerised_national_identity_card(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.pk.cnic import validate\nvalidate = other\nvalidate(x)', 'from stdnum.pk import cnic\ncnic = other\ncnic.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate CNIC.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.pk.cnic import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'pk_cnic_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-pk-cnic-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.pk.cnic import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate CNIC.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-pk-cnic-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc' and 'dist' not in path.parts:
                text = path.read_text(errors='ignore').lower()
                for banned in ('malay' + 'sia', 'malay' + 'sian', 'n' + 'ric', 'national reg' + 'istration'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'pk_cnic_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_cnic(self):
        from stdnum.pk import cnic
        from stdnum.exceptions import InvalidLength, InvalidFormat, InvalidComponent
        for name in ('validate', 'is_valid', 'compact', 'clean', 'format',
                     'get_gender', 'get_province'):
            self.assertTrue(callable(getattr(cnic, name)))
        for name in ('calc_check_digit', 'checksum', 'mask', 'info'):
            self.assertFalse(hasattr(cnic, name), name)
        for value in ('34201-0891231-8', '3420108912318', '42201-0397640-8',
                      '3420108912311', '3420108912319', '3420108912312',
                      ' 34201-0891231-8 ',
                      '\uff13\uff14\uff12\uff10\uff11\uff10\uff18\uff19\uff11\uff12\uff13\uff11\uff18'):
            self.assertTrue(cnic.is_valid(value), value)
        cases = ((InvalidLength, ('342010891231', '34201089123188')),
                 (InvalidFormat, ('342010891231A', 'A420108912318', '',
                                  '34201 0891231 8', '34201/0891231/8',
                                  '34201.0891231.8', 'A', '123A')),
                 (InvalidComponent, ('0420108912318', '8420108912318',
                                     '9420108912318', '3420108912310',
                                     '0000000000000', '9999999999999')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    cnic.validate(value)
        self.assertEqual(cnic.compact('34201-0891231-8'), '3420108912318')
        self.assertEqual(cnic.validate('34201-0891231-8'), '3420108912318')
        self.assertEqual(cnic.format('3420108912318'), '34201-0891231-8')
        self.assertEqual(cnic.get_gender('3420108912318'), 'F')
        self.assertEqual(cnic.get_gender('3420108912311'), 'M')
        self.assertIsNone(cnic.get_gender('3420108912310'))
        self.assertEqual(cnic.get_province('4220103976408'), 'Sindh')
        self.assertEqual(cnic.get_province('3420108912318'), 'Punjab')
        self.assertIsNone(cnic.get_province('8420108912318'))


if __name__ == '__main__':
    unittest.main()
