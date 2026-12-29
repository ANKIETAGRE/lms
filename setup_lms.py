import argparse
import getpass
import json

from app import db, password

TITLE = "Machine Learning Basics"
PAGES = [
    "Overfitting occurs when a model learns the training data too closely, including its noise. It can score highly on training examples but perform poorly on unseen data. Use a validation set or cross-validation to check generalization. A simpler model, regularization, or more representative data can help.",
    "Precision is the fraction of predicted positives that are actually positive. Recall is the fraction of actual positives the model finds. F1 is the harmonic mean of precision and recall. Use a confusion matrix to count false positives and false negatives."
]

def sample_pdf():
    # A tiny valid PDF with two pages and selectable text, no external generator.
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [4 0 R 6 0 R] /Count 2 >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    import textwrap
    for i, p in enumerate(PAGES):
        page_id = 4+2*i
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {page_id+1} 0 R >>".encode())
        commands = ["BT /F1 14 Tf 19 TL 55 715 Td"]
        for line in textwrap.wrap(p,75):
            safe=line.replace("\\","\\\\").replace("(","\\(").replace(")","\\)")
            commands.append(f"({safe}) Tj T*")
        stream=("\n".join(commands)+"\nET").encode()
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode()+stream+b"\nendstream")
    pdf=bytearray(b"%PDF-1.4\n")
    offsets=[0]
    for i,obj in enumerate(objects,1):
        offsets.append(len(pdf))
        pdf.extend(f"{i} 0 obj\n".encode()+obj+b"\nendobj\n")
    xref=len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]: pdf.extend(f"{off:010d} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(pdf)

def demo():
    with db() as c:
        for role in ("teacher","student"):
            c.execute("INSERT OR IGNORE INTO users(email,name,role,secret) VALUES(?,?,?,?)",(role+"@demo.local","Demo "+role.title(),role,password("LocalDemo2026!")))
        tid=c.execute("SELECT id FROM users WHERE email='teacher@demo.local' AND role='teacher'").fetchone()
        sid=c.execute("SELECT id FROM users WHERE email='student@demo.local' AND role='student'").fetchone()
        if not tid or not sid: raise RuntimeError("Demo account conflicts with an existing user")
        item=c.execute("SELECT id FROM courses WHERE code='MLDEMO2026' AND teacher=?",(tid["id"],)).fetchone()
        if item: return
        cid=c.execute("INSERT INTO courses(title,teacher,code) VALUES(?,?,'MLDEMO2026')",(TITLE,tid["id"])).lastrowid
        c.execute("INSERT INTO members VALUES(?,?)",(cid,sid["id"]))
        c.execute("INSERT INTO materials(course,title,pdf,pages) VALUES(?,?,?,?)",(cid,"Model Generalization · Notes",sample_pdf(),json.dumps(PAGES)))
        c.execute("INSERT INTO assignments(course,question,rubric) VALUES(?,?,?)",(cid,"What is overfitting, and how would you detect it?","Explain training vs. unseen performance.\nName a validation method."))
    print("Demo ready. Sign in with teacher@demo.local or student@demo.local; password: LocalDemo2026!")

def add_user(role,email,name):
    pwd=getpass.getpass("New password (12+ characters): ")
    if len(pwd)<12 or len(pwd)>128 or pwd!=getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords must match and contain 12–128 characters.")
    with db() as c:
        c.execute("INSERT INTO users(email,name,role,secret) VALUES(?,?,?,?)",(email.strip().lower(),name.strip(),role,password(pwd)))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    commands=p.add_subparsers(dest="mode",required=True)
    commands.add_parser("demo")
    user=commands.add_parser("user")
    user.add_argument("role",choices=["teacher","student"])
    user.add_argument("email")
    user.add_argument("name")
    a=p.parse_args()
    if a.mode=="demo": demo()
    else: add_user(a.role,a.email,a.name)
