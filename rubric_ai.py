"""Offline evidence matching for all-MiniLM-L6-v2. No network or model downloads."""
import json
import os
import re
from functools import lru_cache
from pathlib import Path


def model_dir():
    override = os.getenv("LMS_MINILM_DIR")
    if override:
        return Path(override)
    for cache in (os.getenv("HF_HUB_CACHE"), Path(os.getenv("HF_HOME", Path.home()/".cache/huggingface"))/"hub",
                  Path("D:/huggingface/hub")):
        if cache:
            for path in sorted(Path(cache).glob("models--sentence-transformers--all-MiniLM-L6-v2/snapshots/*/model.safetensors")):
                if (path.parent/"tokenizer.json").is_file():
                    return path.parent
    raise FileNotFoundError("MiniLM unavailable")


@lru_cache(maxsize=1)
def load_model():
    import numpy as np
    from tokenizers import Tokenizer
    folder = model_dir()
    path = folder/"model.safetensors"
    with path.open("rb") as f:
        size = int.from_bytes(f.read(8),"little")
        if size > 1000000:
            raise ValueError("Invalid model")
        header = json.loads(f.read(size))
    data = np.memmap(path, dtype="<f4", mode="r", offset=size+8)
    weights = {}
    for name,item in header.items():
        if item.get("dtype")=="F32":
            start,end = item["data_offsets"]
            weights[name] = data[start//4:end//4].reshape(item["shape"])
    tokenizer = Tokenizer.from_file(str(folder/"tokenizer.json"))
    # No batching: padding would pollute attention and mean pooling.
    tokenizer.no_padding()
    tokenizer.no_truncation()
    return tokenizer,weights


def embed(sentences):
    """Six-layer MiniLM encoder, unpadded sequences, mean pooling and L2 normalization."""
    import numpy as np
    tokenizer,w = load_model()

    def norm(x,key):
        centered = x-x.mean(-1,keepdims=True)
        return centered/np.sqrt((centered**2).mean(-1,keepdims=True)+1e-12)*w[key+".weight"]+w[key+".bias"]

    def linear(x,key):
        return x@w[key+".weight"].T+w[key+".bias"]

    def encode(text):
        ids = tokenizer.encode(text).ids
        n = len(ids)
        if n > 256:
            raise ValueError("Long passage")
        x = norm(w["embeddings.word_embeddings.weight"][ids]+w["embeddings.position_embeddings.weight"][:n]
                 +w["embeddings.token_type_embeddings.weight"][0],"embeddings.LayerNorm")
        for i in range(6):
            root = f"encoder.layer.{i}."
            q,k,v = [linear(x,root+"attention.self."+key).reshape(n,12,32).transpose(1,0,2)
                     for key in ("query","key","value")]
            att = (q@k.transpose(0,2,1))/np.sqrt(np.float32(32))
            probs = np.exp(att-att.max(-1,keepdims=True))
            context = ((probs/probs.sum(-1,keepdims=True))@v).transpose(1,0,2).reshape(n,384)
            x = norm(x+linear(context,root+"attention.output.dense"),root+"attention.output.LayerNorm")
            z = linear(x,root+"intermediate.dense")
            # Tanh approximation to GELU
            z = .5*z*(1+np.tanh(.79788456*(z+.044715*z**3)))
            x = norm(x+linear(z,root+"output.dense"),root+"output.LayerNorm")
        vector = x.mean(0)
        return vector/np.linalg.norm(vector)
    return np.stack([encode(s) for s in sentences])


def check(question,rubric,answer,encoder=embed):
    criteria = [s.strip() for s in re.split(r"\n+|;\s*|(?<!\bvs\.)(?<=[.!?])\s+",rubric) if s.strip()]
    answer = re.sub(r"(?<=\w)\n(?=[a-z])"," ",answer)
    lines = [s.strip() for s in re.split(r"\n+|(?<=[.!?])\s+",answer) if s.strip()]
    if not criteria or not lines or len(criteria)>20 or len(lines)>100:
        raise ValueError("Review manually or use up to 20 criteria and 100 answer lines.")
    passages = list(dict.fromkeys(lines+[" ".join(lines[i:i+2]) for i in range(len(lines)-1)]))
    vectors = encoder(criteria+[question]+passages)
    matches = vectors[:len(criteria)+1]@vectors[len(criteria)+1:].T
    rows = []
    for criterion,values in zip(criteria,matches):
        terms = set(re.findall("[a-z]{4,}",criterion.lower()))-{"name","explain","describe","give","list","what","method","with","from","this"}
        def rank(idx):
            overlap = terms.intersection(re.findall("[a-z]{4,}",passages[idx].lower()))
            return float(values[idx])+.23*len(overlap)/max(1,len(terms))
        index = max(range(len(values)),key=rank)
        similarity = float(values[index])
        evidence = passages[index]
        points = 2 if similarity>=.50 else 1 if similarity>=.28 else 0
        if matches[-1].max()<.2 or criterion.lower() in answer.lower():
            points = min(1,points)
        if re.search(r"\b(no|never|not|cannot|incorrect)\b|\[unclear\]",evidence,re.I):
            points = min(1,points)
        tip = ""
        if re.search(r"\bvalidation (?:method|technique|strategy)\b",criterion,re.I) and not re.search(
                r"\b(?:cross[ -]?validation|hold[ -]?out|validation (?:set|split)|k[ -]?fold|leave[ -]?one[ -]?out|bootstrap|train[ /-]+(?:test|validation) split)\b",answer,re.I):
            points = min(points,1)
            tip = "Name a specific method, such as cross-validation, and explain how you would use it."
        if not tip and points<2:
            tip = "Address this criterion directly and support it with an example."
        rows.append({"tip":tip,"criterion":criterion,"points":points,"evidence":evidence if points else ""})
    feedback = []
    for row in rows:
        label = ["No clear evidence","Partial evidence","Relevant evidence"][row["points"]]
        feedback.append(f'{label} for “{row["criterion"]}”'+(f' — “{row["evidence"]}”' if row["evidence"] else "")+(" "+row["tip"] if row["tip"] else ""))
    score = round(100*sum(r["points"] for r in rows)/(2*len(rows)))
    return {"score":score,"criteria":rows,"feedback":"\n".join(feedback)[:8000],"model":"MiniLM-L6-v2"}

