"""Review a local case in JSON, optionally requesting GPT with explicit consent."""
import argparse
import json
from review_case import Case
from gpt_review import ask

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("case")
    p.add_argument("--ask",help="Query the API; absent means offline analysis only")
    p.add_argument("--pages",type=int,nargs="+",default=[1])
    p.add_argument("--authorize-api",action="store_true")
    p.add_argument("--images",action="store_true")
    p.add_argument("--mode",choices=["analysis","chat","reduction"],default="analysis")
    a=p.parse_args()
    case=Case(a.case)
    result=ask(case,a.ask,a.pages,authorized=a.authorize_api,images=a.images,mode=a.mode) if a.ask else case.overview()
    print(json.dumps(result,indent=2,ensure_ascii=True))

if __name__=="__main__":
    main()
