"""Command line entrypoint; use `python -m tolstack.cli --help`."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .examples import generate_demo
from .engine import analyze_files
from .creo import export_active_from_creo, import_step_into_creo


def main(argv=None):
    parser=argparse.ArgumentParser(prog="tolstack",description="Color-coded STEP tolerance prototype")
    commands=parser.add_subparsers(dest="command",required=True)
    gen=commands.add_parser("generate-demo",help="Create colored sample STEP files and config")
    gen.add_argument("--out",default="examples")
    a=commands.add_parser("analyze",help="Analyze one STEP using a tolerance JSON config")
    a.add_argument("--step",required=True)
    a.add_argument("--config",required=True)
    a.add_argument("--out",default="report.json")
    a.add_argument("--skip-solid-pairs",action="store_true",help="Skip pairwise nominal B-rep collision checks")
    e=commands.add_parser("creo-export",help="Export live active Creo model via CREOSON/Creopyson")
    e.add_argument("--out",default="exported")
    e.add_argument("--filename",default="creo_tolerance_export.step")
    e.add_argument("--host",default="localhost")
    e.add_argument("--port",type=int,default=9056)
    imp=commands.add_parser("creo-import-demo",help="Import a STEP sample into a live Creo session")
    imp.add_argument("--step",required=True)
    imp.add_argument("--model-name",default="TOLERANCE_DEMO")
    imp.add_argument("--host",default="localhost")
    imp.add_argument("--port",type=int,default=9056)
    args=parser.parse_args(argv)
    if args.command=="generate-demo":
        print(json.dumps(generate_demo(args.out),indent=2))
    elif args.command=="analyze":
        report=analyze_files(args.step,args.config,args.out,check_solids=not args.skip_solid_pairs)
        print(f"Saved {args.out}: {len(report['findings'])} finding(s), {report['face_count']} faces")
        for f in report["findings"]:
            print(f"  {f['type']}: {'PASS' if f['pass'] else 'FAIL'}")
        for w in report["warnings"]:print("  NOTICE:",w)
    elif args.command=="creo-export":
        print(json.dumps(export_active_from_creo(args.out,filename=args.filename,
                                host=args.host,port=args.port),indent=2))
    elif args.command=="creo-import-demo":
        print(json.dumps(import_step_into_creo(args.step,model_name=args.model_name,
                                host=args.host,port=args.port),indent=2))

if __name__=="__main__":
    main()
