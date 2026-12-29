import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

scratch=tempfile.TemporaryDirectory()
os.environ["LMS_DB"]=scratch.name+"/lms.db"
os.environ.pop("LMS_OLLAMA_MODEL",None)
os.environ.pop("LMS_EMBED_MODEL",None)

from fastapi.testclient import TestClient
import app as lms
from setup_lms import demo,sample_pdf

HEAD={"X-LMS-Client":"1"}

def signed(role):
    c=TestClient(lms.app,headers=HEAD)
    assert c.post("/api/login",json={"email":role+"@demo.local","password":"LocalDemo2026!"}).status_code==200
    return c

class LMS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        demo()
        cls.t=signed("teacher")
        cls.s=signed("student")

    def make_assignment(self):
        r=self.t.post("/api/courses/1/assignments",json={"question":"Explain model validation","rubric":"Mention unseen data."})
        self.assertEqual(r.status_code,200)
        return r.json()["id"]

    def test_portals_and_review_queue(self):
        clients = {}
        for role in ("student","teacher"):
            client = TestClient(lms.app,headers=HEAD)
            clients[role] = client
            for page in ("login","signup","dashboard"):
                self.assertEqual(client.get(f"/{role}/{page}").status_code,200)
            data = dict(role=role,email=f"{role}@example.org",name=role,password="SamplePass123")
            self.assertEqual(client.post("/api/signup",json=data).status_code,200)
            self.assertEqual(client.post("/api/signup",json=data).status_code,409)
            self.assertEqual(client.get("/api/me").json()["role"],role)
            if role=="student":
                wrong = dict(data,role="teacher")
                self.assertEqual(client.post("/api/login",json=wrong).status_code,401)
        t,s = clients["teacher"],clients["student"]
        course = t.post("/api/courses",json={"title":"Review lab"}).json()
        cid = course["id"]
        code = t.get(f"/api/courses/{cid}").json()["code"]
        self.assertEqual(s.post("/api/join",json={"code":code}).status_code,200)
        root = f"/api/courses/{cid}/assignments"
        aid = t.post(root,json={"question":"What is validation?","rubric":"Mention unseen data"}).json()["id"]
        self.assertEqual(s.get("/api/dashboard").json(),{str(cid):1})
        raw = (lms.ROOT/"samples"/"answer-sheet.png").read_bytes()
        sid = s.post(f"{root}/{aid}/submit",files={"scan":("sheet.png",raw,"image/png")}).json()["id"]
        self.assertEqual(s.get("/api/dashboard").json(),{})
        path = f"{root}/{aid}/submissions/{sid}"
        self.assertEqual(s.get(path+"/scan").status_code,403)
        self.assertEqual(t.get(path+"/scan").content,raw)
        with patch.object(lms,"extract_text",return_value={"text":"Unseen data","provider":"gemini"}):
            transcript = t.post(path+"/ocr",json={}).json()["text"]
        with patch.object(lms,"local_model",return_value="Good evidence") as model:
            draft = t.post(path+"/draft",json={"transcript":transcript}).json()
            self.assertIn(transcript,model.call_args.args[0])
            self.assertEqual(draft["text"],"Good evidence")
        self.assertEqual(t.get("/api/dashboard").json(),{str(cid):1})
        self.assertIsNone(s.get(f"/api/courses/{cid}").json()["assignments"][0]["feedback"])
        grade = dict(transcript=transcript,score=89,feedback="Teacher revision")
        self.assertEqual(t.post(path+"/grade",json=grade).status_code,200)
        self.assertEqual(t.get("/api/dashboard").json(),{})
        self.assertEqual(s.get(f"/api/courses/{cid}").json()["assignments"][0]["feedback"],grade["feedback"])

    def test_session_and_permissions(self):
        c=TestClient(lms.app)
        self.assertEqual(c.get("/api/courses").status_code,401)
        self.assertEqual(c.post("/api/login",json={}).status_code,403)
        self.assertEqual(self.s.post("/api/courses",json={"title":"Unauthorized"}).status_code,403)
        self.assertIsNone(self.s.get("/api/courses/1").json()["code"])
        other=signed("student")
        self.assertEqual(other.post("/api/logout",json={}).status_code,200)
        self.assertEqual(other.get("/api/me").status_code,401)

    def test_create_join_and_visibility(self):
        create=self.t.post("/api/courses",json={"title":"Data Science"}).json()
        cid=create["id"]
        self.assertEqual(self.s.get(f"/api/courses/{cid}").status_code,404)
        code=self.t.get(f"/api/courses/{cid}").json()["code"]
        self.assertEqual(self.s.post("/api/join",json={"code":code}).json()["id"],cid)
        self.assertEqual(self.s.get(f"/api/courses/{cid}").status_code,200)

    def test_pdf_upload_ask_summary_guide_download(self):
        r=self.t.post("/api/courses/1/materials",data={"title":"Validation notes"},files={"file":("notes.pdf",sample_pdf(),"application/pdf")})
        self.assertEqual(r.status_code,200,r.text)
        path="/api/courses/1/materials/"+str(r.json()["id"])
        self.assertTrue(self.s.get(path+"/pdf").content.startswith(b"%PDF"))
        x=self.s.post(path+"/study",json={"task":"ask","question":"What is overfitting?"}).json()
        self.assertEqual(x["sources"][0]["page"],1)
        self.assertIn("unseen data",x["sources"][0]["excerpt"])
        x=self.s.post(path+"/study",json={"task":"ask","question":"xylophone postage"}).json()
        self.assertEqual(x["sources"],[])
        for task in ["summary","guide"]:
            self.assertEqual(len(self.s.post(path+"/study",json={"task":task}).json()["sources"]),2)

    def test_assignment_review_and_grade(self):
        aid=self.make_assignment()
        p=f"/api/courses/1/assignments/{aid}"
        r=self.s.post(p+"/submit",data={"answer":"Use data the model has not seen."})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.s.post(p+"/submit",data={"answer":"duplicate"}).status_code,409)
        self.assertEqual(self.s.get(p+"/submissions").status_code,403)
        sid=r.json()["id"]; review=p+f"/submissions/{sid}"
        d=self.t.post(review+"/draft",json={"transcript":""}).json()
        self.assertIn("Mention unseen data",d["text"])
        self.assertEqual(self.s.post(review+"/grade",json={"score":100,"feedback":"fake","transcript":""}).status_code,403)
        self.assertEqual(self.t.post(review+"/grade",json={"score":85,"feedback":"Correct; mention a holdout split.","transcript":""}).status_code,200)
        a=next(x for x in self.s.get("/api/courses/1").json()["assignments"] if x["id"]==aid)
        self.assertEqual(a["score"],85)
        self.assertIn("holdout",a["feedback"])

    def test_ai_teacher_control(self):
        import rubric_ai
        try:
            rubric_ai.load_model()
        except (ImportError,FileNotFoundError):
            self.skipTest("MiniLM not configured")
        q="What is overfitting, and how would you detect it?"
        rubric="Explain training vs. unseen performance.\nName a validation method."
        aid=self.t.post("/api/courses/1/assignments",json=dict(question=q,rubric=rubric)).json()["id"]
        root=f"/api/courses/1/assignments/{aid}"
        raw=(lms.ROOT/"samples"/"answer-sheet.png").read_bytes()
        sid=self.s.post(root+"/submit",files={"scan":("sample.png",raw)}).json()["id"]
        path=f"{root}/submissions/{sid}"
        text="It performs worse on unseen data. I would check the gap between training and validation performance."
        if lms.windows_language():
            text=self.t.post(path+"/ocr",json={"provider":"windows"}).json()["text"]
        data={"transcript":text}
        self.assertEqual(self.s.post(path+"/check",json=data).status_code,403)
        self.assertEqual(self.t.post(path+"/check",json={"transcript":" "}).status_code,422)
        result=self.t.post(path+"/check",json=data).json()
        self.assertEqual([r["points"] for r in result["criteria"]],[2,1])
        self.assertEqual(result["score"],75)
        self.assertIn("cross-validation",result["feedback"])
        other=self.t.post(path+"/check",json={"transcript":"My favourite food is pasta."}).json()
        self.assertEqual(other["score"],0)
        self.assertIsNone(self.t.get(root+"/submissions").json()[0]["score"])
        grade=dict(data,score=83,feedback="Teacher review")
        self.assertEqual(self.s.post(path+"/grade",json=grade).status_code,403)
        self.assertEqual(self.t.post(path+"/grade",json=grade).status_code,200)
        a=next(x for x in self.s.get("/api/courses/1").json()["assignments"] if x["id"]==aid)
        self.assertEqual((a["score"],a["feedback"]),(83,"Teacher review"))

    def test_windows_review(self):
        if not lms.windows_language():
            self.skipTest("Windows OCR language unavailable")
        aid=self.make_assignment()
        root=f"/api/courses/1/assignments/{aid}"
        raw=(lms.ROOT/"samples"/"answer-sheet.png").read_bytes()
        for sample in (b"", b"not a scan"):
            self.assertIn(self.s.post(root+"/submit",files={"scan":("bad.png",sample)}).status_code,(400,422))
        sid=self.s.post(root+"/submit",files={"scan":("answer.png",raw)}).json()["id"]
        path=root+f"/submissions/{sid}"
        body={"provider":"windows"}
        self.assertEqual(self.s.post(path+"/ocr",json=body).status_code,403)
        result=self.t.post(path+"/ocr",json=body)
        self.assertEqual(result.status_code,200,result.text)
        text=result.json()["text"]
        self.assertIn("validation",text.lower())
        data={"transcript":text+" (checked)"}
        self.assertEqual(self.s.post(path+"/transcript",json=data).status_code,403)
        self.assertEqual(self.t.post(path+"/transcript",json=data).status_code,200)
        row=self.t.get(root+"/submissions").json()[0]
        self.assertEqual(row["transcript"],data["transcript"])
        self.assertIsNone(row["score"])
        self.assertIsNone(row["feedback"])
        self.assertEqual(self.t.post(path+"/draft",json=data).status_code,200)
        grade=dict(data,score=87,feedback="Teacher approved")
        self.assertEqual(self.t.post(path+"/grade",json=grade).status_code,200)
        self.assertEqual(self.t.post(path+"/transcript",json=data).status_code,409)
        a=next(x for x in self.s.get("/api/courses/1").json()["assignments"] if x["id"]==aid)
        self.assertEqual(a["score"],87)
        self.assertNotIn("transcript",a)

    def test_scan_visibility_and_ocr(self):
        import shutil
        if not shutil.which("tesseract"): self.skipTest("Tesseract missing")
        from PIL import Image,ImageDraw,ImageFont
        p=f"/api/courses/1/assignments/{self.make_assignment()}"
        im=Image.new("RGB",(850,200),"white")
        try: font=ImageFont.truetype("DejaVuSans.ttf",42)
        except OSError: self.skipTest("DejaVu Sans font unavailable")
        ImageDraw.Draw(im).text((24,44),"Validation uses unseen data.",fill="black",font=font)
        b=io.BytesIO();im.save(b,format="PNG")
        r=self.s.post(p+"/submit",files={"scan":("answer.png",b.getvalue(),"image/png")})
        self.assertEqual(r.status_code,200,r.text)
        url=p+"/submissions/"+str(r.json()["id"])
        self.assertEqual(self.s.get(url+"/scan").status_code,403)
        self.assertEqual(self.t.get(url+"/scan").content,b.getvalue())
        result=self.t.post(url+"/ocr",json={})
        self.assertEqual(result.status_code,200,result.text)
        self.assertIn("unseen data",result.json()["text"].lower())

    def test_gemini_ocr_routes_simulated(self):
        aid=self.make_assignment()
        p=f"/api/courses/1/assignments/{aid}"
        png_bytes=b"\x89PNG\r\n\x1a\n"+b"\x00"*24
        r=self.s.post(p+"/submit",files={"scan":("answer.png",png_bytes,"image/png")})
        self.assertEqual(r.status_code,200,r.text)
        sid=r.json()["id"]
        with patch.object(lms,"extract_text",return_value={"text":"1. Use a validation set.","provider":"gemini","model":"gemini-3.8-flash"}) as mock_ocr:
            res=self.t.post(f"{p}/submissions/{sid}/ocr",json={"mode":"notebook"})
            self.assertEqual(res.status_code,200,res.text)
            self.assertEqual(res.json()["provider"],"gemini")
            self.assertEqual(mock_ocr.call_args.kwargs["mode"],"notebook")

            quick=self.s.post("/api/ocr",data={"mode":"notebook"},files={"file":("notes.png",png_bytes,"image/png")})
            self.assertEqual(quick.status_code,200,quick.text)
            self.assertIn("validation set",quick.json()["text"])

        with patch.dict(os.environ,{"GEMINI_API_KEY":"fake-key"}):
            st=self.s.get("/api/ocr/status")
            self.assertEqual(st.status_code,200)
            self.assertTrue(st.json()["gemini"])

    def test_hybrid_with_simulated_embeddings(self):
        lms.embed_documents.cache_clear()
        with patch.dict(os.environ,{"LMS_EMBED_MODEL":"test"}), patch.object(lms,"embed",side_effect=[[[1,0],[0,1]],[[1,0]]]):
            results,mode=lms.hybrid_rank([(1,"overfitting"),(2,"recall")],"memorization")
            self.assertEqual(results,[(1,"overfitting")])
            self.assertEqual(mode,"hybrid retrieval")
        lms.embed_documents.cache_clear()

    def test_local_ai_draft_with_simulated_model(self):
        aid=self.make_assignment()
        p=f"/api/courses/1/assignments/{aid}"
        sid=self.s.post(p+"/submit",data={"answer":"Use unseen data."}).json()["id"]
        with patch.object(lms,"local_model",return_value="Good start. Name a validation split.") as model:
            ans=self.t.post(p+f"/submissions/{sid}/draft",json={"transcript":""}).json()
        self.assertIn("Local AI",ans["mode"])
        self.assertIn("Use unseen data",model.call_args.args[0])
        self.assertIsNone(next(x for x in self.s.get("/api/courses/1").json()["assignments"] if x["id"]==aid)["score"])

if __name__=="__main__":
    unittest.main()
