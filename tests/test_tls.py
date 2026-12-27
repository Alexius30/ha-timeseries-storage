"""Exercise certificate validation without contacting PostgreSQL."""
from pathlib import Path
import ssl
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from custom_components.ha_timeseries_storage import database as db


class TrustTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.enterContext(patch.object(db, "CA_ROOT", self.root))

    def test_options(self):
        for mode in db.TLS_MODES:
            self.assertEqual(db.tls_option(mode, ""), mode)
        for mode in ("disable", "prefer", "invalid"):
            with self.assertRaisesRegex(db.CheckError, "^tls_mode$"):
                db.tls_option(mode, "ca.crt")
        invalid = self.root / "bad.pem"
        invalid.write_text("invalid")
        for path in (invalid, self.root / "missing.crt", Path(__file__)):
            with self.assertRaisesRegex(db.CheckError, "^ca_file$"):
                db.tls_option("verify-full", str(path))

    def test_handshake(self):
        def generate(args):
            subprocess.run(["openssl", *args.split()], cwd=self.root, check=True,
                           capture_output=True)

        for name in ("ca", "other"):
            generate(f"req -new -x509 -nodes -newkey ec -pkeyopt ec_paramgen_curve:P-256 "
                     f"-subj /CN={name} -keyout {name}.key -out {name}.crt "
                     "-addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign")
        generate(f"req -new -nodes -newkey ec -pkeyopt ec_paramgen_curve:P-256 "
                 f"-subj /CN={db.HOST} -keyout server.key -out server.csr")
        (self.root / "ext").write_text(f"subjectAltName=DNS:{db.HOST}\n")
        for days in (1, 0):
            generate(f"x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial "
                     f"-extfile ext -days {days} -out server.crt")
            server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.load_cert_chain(self.root / "server.crt", self.root / "server.key")

            def handshake(host=db.HOST, mode="verify-full", ca="ca.crt"):
                ctx = db.tls_option(mode, str(self.root / ca))
                incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
                client = ctx.wrap_bio(incoming, outgoing, server_hostname=host)
                peer = server.wrap_bio(outgoing, incoming, server_side=True)
                for _ in range(10):
                    try:
                        client.do_handshake()
                        return
                    except ssl.SSLWantReadError:
                        try:
                            peer.do_handshake()
                        except ssl.SSLWantReadError:
                            pass
                self.fail("TLS handshake stalled")

            if days:
                handshake()
                handshake("wrong", "verify-ca")
                for args in (dict(host="wrong"), dict(ca="other.crt"),
                             dict(mode="verify-ca", ca="other.crt")):
                    with self.assertRaises(ssl.SSLCertVerificationError):
                        handshake(**args)
            else:
                with self.assertRaises(ssl.SSLCertVerificationError) as error:
                    handshake()
                self.assertEqual(error.exception.verify_code, 10)
