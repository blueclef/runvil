# 최소 프롬프트 런타임: .prompt.md 읽기 -> gateway로 보내기 -> runs/에 결정적 로그 남기기
# 실제 LLM 호출은 gateway/config.json의 provider로 교체한다. 지금은 드라이런 모드.
import pathlib, json, hashlib, datetime
ROOT=pathlib.Path(__file__).resolve().parent.parent
def run(prompt_path, variables):
    text=pathlib.Path(prompt_path).read_text(encoding="utf-8")
    for k,v in variables.items(): text=text.replace("{"+k+"}", str(v))
    digest=hashlib.sha256(text.encode()).hexdigest()[:12]
    out={"prompt":str(prompt_path),"digest":digest,"variables":variables,"rendered":text[:500],"status":"dry-run — gateway 연결 후 LLM 출력으로 교체","at":datetime.datetime.now().isoformat()}
    (ROOT/"runs"/f"{digest}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out
if __name__=="__main__":
    print(run(ROOT/"prompts"/"news"/"collect-verify.prompt.md", {"source_url":"https://example.com/news","raw_text":"예시 뉴스 본문"}))
