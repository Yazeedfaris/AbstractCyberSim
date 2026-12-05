"""Provider-neutral usage diagnostics; never change episode budget accounting."""
from dataclasses import asdict, dataclass
from decimal import Decimal

VERSION = 'context_usage_v1'


def count(value):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError('Usage must be a nonnegative integer or unknown')
    return value


@dataclass(frozen=True)
class Pricing:
    label: str
    currency: str
    per_tokens: int
    input_price: Decimal
    output_price: Decimal
    cached_input_price: Decimal | None = None

    @classmethod
    def from_config(cls, data):
        if not data.get('label') or not data.get('currency') or not count(data['per_tokens']):
            raise ValueError('Explicit label, currency and token unit required')
        rates={}
        for name in ('input_price','output_price','cached_input_price'):
            value=data.get(name)
            if value is None and name=='cached_input_price':rates[name]=None;continue
            if isinstance(value,bool):raise ValueError('Invalid price')
            rate=Decimal(str(value))
            if not rate.is_finite() or rate < 0:raise ValueError('Invalid price')
            rates[name]=rate
        return cls(data['label'],data['currency'],data['per_tokens'],**rates)


@dataclass(frozen=True)
class Usage:
    provider: str
    model: str
    actor: str
    role: str
    tick: int | None
    input_tokens: int | None
    output_tokens: int | None
    cached_input_tokens: int | None = None
    latency_seconds: float | None = None
    unknown_accounted_reservation: int = 0
    repair: bool = False
    retrieval_rounds: int = 0

    def __post_init__(self):
        for field in ('input_tokens','output_tokens','cached_input_tokens','unknown_accounted_reservation','tick'):
            count(getattr(self,field))
        if self.role not in ('worker','coordinator') or not self.actor or not self.provider or not self.model:
            raise ValueError('Invalid usage identity')
        if self.cached_input_tokens is not None and self.input_tokens is not None and self.cached_input_tokens>self.input_tokens:
            raise ValueError('Cached subset exceeds input')
        count(self.retrieval_rounds)
        if self.latency_seconds is not None and (type(self.latency_seconds) not in (int,float) or not 0<=self.latency_seconds<float('inf')):
            raise ValueError('Invalid latency')

    def cost(self, pricing, *, assume_no_cache=False):
        cached=self.cached_input_tokens
        if cached is None and assume_no_cache:cached=0
        complete=(self.input_tokens is not None and self.output_tokens is not None and cached is not None
                  and (cached==0 or pricing.cached_input_price is not None))
        total=None
        if complete:
            total=((self.input_tokens-cached)*pricing.input_price+cached*(pricing.cached_input_price or Decimal(0))
                   +self.output_tokens*pricing.output_price)/pricing.per_tokens
        return dict(pricing=pricing.label,currency=pricing.currency,estimated_token_only_cost=str(total) if total is not None else None,
            complete=complete,cached_input_assumed_zero=self.cached_input_tokens is None and assume_no_cache,
            reservations_priced=False,not_a_provider_invoice=True)


def from_ollama(record, *, tick=None):
    data=record.get('response') or {}
    def measured(key):
        value=data.get(key)
        return value if type(value) is int and value>=0 else None
    return Usage(provider='ollama',model=record['model_requested'],actor=record['actor'],role=record['role'],tick=tick,
        input_tokens=measured('prompt_eval_count'),output_tokens=measured('eval_count'),
        cached_input_tokens=measured('cached_input_tokens'),latency_seconds=record.get('latency_seconds'),
        unknown_accounted_reservation=record.get('charged_tokens',0) if record.get('usage_status')=='unknown_reserved' else 0,
        repair='format_repair' in record.get('input',{}))


def summarize(usages, pricing=None, *, assume_no_cache=False):
    rows=list(usages);costs=[u.cost(pricing,assume_no_cache=assume_no_cache) for u in rows] if pricing else []
    complete=bool(pricing) and all(c['complete'] for c in costs)
    return dict(version=VERSION,model_calls=len(rows),coordinator_calls=sum(u.role=='coordinator' for u in rows),
        format_repairs=sum(u.repair for u in rows),retrieval_rounds=sum(u.retrieval_rounds for u in rows),
        known_input_tokens=sum(u.input_tokens or 0 for u in rows),known_output_tokens=sum(u.output_tokens or 0 for u in rows),
        unknown_usage_calls=sum(u.input_tokens is None or u.output_tokens is None for u in rows),
        unknown_accounted_reservations=sum(u.unknown_accounted_reservation for u in rows),
        measured_latency_seconds=sum(u.latency_seconds for u in rows) if all(u.latency_seconds is not None for u in rows) else None,
        estimated_token_only_cost=str(sum((Decimal(c['estimated_token_only_cost']) for c in costs),Decimal(0))) if complete else None,
        pricing=pricing.label if pricing else None,currency=pricing.currency if pricing else None,
        reservations_priced=False,cost_assumes_no_cache=assume_no_cache,
        per_actor={actor:dict(model_calls=sum(u.actor==actor for u in rows),
            known_input_tokens=sum(u.input_tokens or 0 for u in rows if u.actor==actor),
            known_output_tokens=sum(u.output_tokens or 0 for u in rows if u.actor==actor)) for actor in sorted({u.actor for u in rows})})


def as_record(usage):
    return dict(version=VERSION,**asdict(usage))
