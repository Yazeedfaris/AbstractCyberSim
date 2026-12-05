"""Aggregate existing local transcripts, no generation. Prices must be supplied."""
import argparse
import asyncio
import json
from pathlib import Path

from backend.app.context_accounting import Pricing, from_ollama, summarize
from backend.app.context_management import section_tokens


def load(path):
    rows=[]
    with Path(path).open(encoding='utf-8') as f:
        for line in f:
            if len(line.encode())>2_000_000 or len(rows)>=10000:raise ValueError('Report input bound exceeded; no partial report')
            if line.strip():rows.append(json.loads(line))
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--transcript',type=Path,required=True)
    parser.add_argument('--pricing',type=Path)
    parser.add_argument('--assume-no-cache',action='store_true',help='Explicit hypothetical pricing assumption, not measured cache usage')
    parser.add_argument('--section-tokens',action='store_true',help='Opt-in metadata/native-vocabulary counting, never inference; pinned Ollama scope only')
    args=parser.parse_args();rows=load(args.transcript)
    usage=[from_ollama(r) for r in rows if r.get('dispatched')]
    pricing=None
    if args.pricing:
        data=json.loads(args.pricing.read_text(encoding='utf-8'))
        pricing=Pricing.from_config(data['pricing_scenarios'][0] if 'pricing_scenarios' in data else data)
    report=summarize(usage,pricing,assume_no_cache=args.assume_no_cache)
    report['generation_requests_dispatched_by_report']=0
    if args.section_tokens:
        from backend.app.token_counting import count_requests
        if len(rows)!=1:parser.error('--section-tokens requires exactly one transcript record to bound analysis')
        report['section_tokens']=asyncio.run(section_tokens(rows[0]['request'],count_requests))
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
