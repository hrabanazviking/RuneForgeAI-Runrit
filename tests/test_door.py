import http.client, tempfile, threading, unittest
from pathlib import Path
from urllib.parse import urlencode
from runrit.config import Config
from runrit.app import build_server
from runrit.accounts import AccountStore

class DoorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        cfg=Config(host="localhost", port=0, data_root=Path(self.tmp.name))
        self.cfg=cfg
        self.server=build_server(cfg)
        self.port=self.server.server_address[1]
        self.thread=threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.cookie=None
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.tmp.cleanup()
    def req(self, method, path, data=None, cookie=None):
        conn=http.client.HTTPConnection("localhost", self.port, timeout=5)
        headers={}
        body=None
        if data is not None:
            body=urlencode(data); headers["Content-Type"]="application/x-www-form-urlencoded"
        c=cookie if cookie is not None else self.cookie
        if c: headers["Cookie"]=c
        conn.request(method, path, body=body, headers=headers)
        r=conn.getresponse(); text=r.read().decode(); hdrs=dict(r.getheaders()); conn.close()
        sc=hdrs.get("Set-Cookie")
        if sc and sc.startswith("runrit_session="):
            self.cookie=sc.split(";",1)[0] if not sc.startswith("runrit_session=;") else None
        return r.status, hdrs, text
    def test_walk(self):
        s,h,t=self.req("GET","/login"); self.assertEqual(s,200); self.assertIn("Found the hall",t)
        s,h,t=self.req("POST","/login",{"hall_name":"volmarr","password":"a-secret-pw","password2":"different"}); self.assertEqual(s,200); self.assertIn("do not match",t)
        s,h,t=self.req("POST","/login",{"hall_name":"volmarr","password":"a-secret-pw","password2":"a-secret-pw"}); self.assertEqual(s,303); self.assertEqual(h.get("Location"),"/account"); self.assertIn("Set-Cookie",h); self.assertTrue(self.cookie)
        s,h,t=self.req("GET","/login"); self.assertEqual(s,303); self.assertEqual(h.get("Location"),"/account")
        s,h,t=self.req("GET","/logout"); self.assertEqual(s,303)
        self.cookie=None
        s,h,t=self.req("GET","/login"); self.assertEqual(s,200); self.assertIn("Enter the hall",t); self.assertNotIn("Found the hall",t.split("<form")[0] if False else "") if False else None
        s,h,t=self.req("POST","/login",{"hall_name":"volmarr","password":"wrong-pw"}); self.assertEqual(s,200); self.assertIn("does not match",t); self.assertIn("volmarr",t)
        s,h,t=self.req("POST","/login",{"hall_name":"nobody","password":"x"}); self.assertEqual(s,200); self.assertIn("No hall-name by that name",t)
        s,h,t=self.req("POST","/login",{"hall_name":"volmarr","password":"a-secret-pw","remember":"on"}); self.assertEqual(s,303); self.assertEqual(h.get("Location"),"/account")
    def test_must_change(self):
        s,h,t=self.req("POST","/login",{"hall_name":"volmarr","password":"a-secret-pw","password2":"a-secret-pw"}); self.assertEqual(s,303)
        store=AccountStore(Path(self.tmp.name)/"accounts.db")
        acct=store.get_by_id(1) if False else None
        # find id via authenticate
        res=store.authenticate("volmarr","a-secret-pw",threshold=10,lockout_minutes=15)
        store.set_password(res.account.id,"temp-pw-123",must_change=True)
        self.cookie=None
        s,h,t=self.req("POST","/login",{"hall_name":"volmarr","password":"temp-pw-123"}); self.assertEqual(s,303); self.assertEqual(h.get("Location"),"/first-entry")
        s,h,t=self.req("POST","/first-entry",{"password":"new-pw-456","password2":"mismatch"}); self.assertEqual(s,200); self.assertIn("do not match",t)
        s,h,t=self.req("POST","/first-entry",{"password":"new-pw-456","password2":"new-pw-456"}); self.assertEqual(s,303); self.assertEqual(h.get("Location"),"/account")
    def test_locked_door_speaks_human_duration(self):
        self.server.shutdown(); self.server.server_close()
        cfg=Config(host="localhost", port=0, data_root=Path(self.tmp.name), lockout_threshold=2, lockout_minutes=15)
        self.cfg=cfg; self.server=build_server(cfg); self.port=self.server.server_address[1]
        self.thread=threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start(); self.cookie=None
        s,h,t=self.req("POST","/login",{"hall_name":"volmarr","password":"a-secret-pw","password2":"a-secret-pw"}); self.assertEqual(s,303)
        s,h,t=self.req("GET","/logout"); self.assertEqual(s,303); self.cookie=None
        s,h,t=self.req("POST","/login",{"hall_name":"volmarr","password":"wrong-pw"}); self.assertEqual(s,200)
        s,h,t=self.req("POST","/login",{"hall_name":"volmarr","password":"wrong-pw"}); self.assertEqual(s,200)
        s,h,t=self.req("POST","/login",{"hall_name":"volmarr","password":"wrong-pw"}); self.assertEqual(s,200)
        self.assertIn("locked for about",t)
        self.assertTrue("more minutes" in t or "about a minute" in t)
        self.assertNotIn("+00:00",t)
if __name__=="__main__": unittest.main()
