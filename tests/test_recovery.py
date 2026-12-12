"""Offline tests. Local fixtures never load a production backup or key."""
import base64
import http.client
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Thread
from types import SimpleNamespace
import unittest
from contextlib import closing

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('vault',ROOT/'scripts/backup/vault.py')
vault=importlib.util.module_from_spec(spec)
spec.loader.exec_module(vault)

class Recovery(unittest.TestCase):
    def test_private_upload_and_read_only_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault.options=SimpleNamespace(router='127.0.0.1',read_only=False)
            vault.archive=Path(tmp)/'baseline.enc'
            payload=base64.b64encode(os.urandom(2048))
            with vault.HTTPServer(('127.0.0.1',0),vault.Vault) as server:
                def send(method,body=b'',path='/baseline.enc'):
                    with closing(http.client.HTTPConnection(*server.server_address,timeout=3)) as conn:
                        conn.request(method,path,body)
                        response=conn.getresponse()
                        return response.status,response.read()
                worker=Thread(target=server.serve_forever,daemon=True)
                worker.start()
                try:
                    self.assertEqual(send('PUT',b'bad')[0],400)
                    self.assertEqual(send('PUT',payload)[0],201)
                    self.assertEqual(send('PUT',payload)[0],403)
                    self.assertEqual(send('GET'),(200,payload))
                    self.assertEqual(send('GET',path='/')[0],404)
                    vault.options.router='192.0.2.1'
                    self.assertEqual(send('GET')[0],404)
                    vault.options.router='127.0.0.1'
                    vault.options.read_only=True
                    self.assertEqual(send('GET'),(200,payload))
                    vault.archive.unlink()
                    self.assertEqual(send('PUT',payload)[0],403)
                finally:
                    server.shutdown()
                    worker.join()
    def test_guard_never_arms_during_drill(self):
        script=(ROOT/'scripts/backup/guard.sh').read_text()
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/'jffs').mkdir()
            (d/'jffs/snapshot.sh').write_text('test "$1" = drill && echo drill >>"'+tmp+'/events"\n')
            script=script.replace('/jffs/f364',tmp+'/jffs').replace('/tmp/f364',tmp)
            script=script.replace('/koolshare/init.d/S95f364-rollback.sh',tmp+'/hook')
            script=script.replace('cat /proc/sys/kernel/random/boot_id','echo testboot').replace('cut -d. -f1 /proc/uptime','echo 123')
            script='flock(){ :; }\nsync(){ :; }\n'+script
            subprocess.run(['sh','-c',script,'guard','drill'],check=True,capture_output=True)
            self.assertEqual((d/'events').read_text(),'drill\n')
            self.assertFalse((d/'jffs/pending').exists())
            self.assertFalse((d/'hook').exists())
    def test_dbus_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            for value in ['', 'a b=$()#', '中文\n二行\n\n', 'literal\\t.', '"\'| ]']:
                (d/'example').write_text(value+'\n')
                code='''val=$(cat example; printf .)
val=${val%.}
val=${val%?}
printf '%s' "$val"'''
                self.assertEqual(subprocess.check_output(['sh','-c',code],cwd=d,text=True),value)
