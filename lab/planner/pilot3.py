"""The planner with the learned board score.

Same search as FixedPlannerPilot (win check first, no duplicate lines, cards scored
after they resolve); every position is judged by the neural network from
planner/valuenet.py instead of the 9 weighted numbers. The network gives a logit
(log-odds of winning), which ranks positions exactly like the win chance does.

Standardisation is folded into the first layer once, so judging a position is one
encode (about 80 microseconds) plus three small matrix products.

The model must carry its feature schema (<model>.schema.json, planner/feature_schema.py): the
ordered inputs it was trained on. The pilot refuses a model without one, a schema whose length is
not the network's input count, a schema the encoder no longer reproduces, and a model whose npz
names another schema. It never falls back to the order today's catalog would build.
"""
from functools import lru_cache

import numpy as np

from planner import ROOT  # noqa: F401
from planner.encode import Encoder, Vocab
from planner.evaluation import WIN_VALUE
from planner.feature_schema import SchemaError, check_model
from planner.pilot2 import FixedPlannerPilot
from planner.valuenet import Net


@lru_cache(maxsize=4)
def _model(path):
    net = Net.load(path)
    W = [w.astype(np.float64) for w in net.W]
    b = [x.astype(np.float64) for x in net.b]
    std = net.std.astype(np.float64)
    mean = net.mean.astype(np.float64)
    W0 = W[0] / std[:, None]
    b0 = b[0] - (mean / std) @ W[0]
    return [W0] + W[1:], [b0] + b[1:]


@lru_cache(maxsize=8)
def _extra(path):
    return Net.load(path).extra


_ENCODERS = {}


def _encoder(engine, model_path, inputs):
    """The encoder for a model's own input order, from its feature schema (checked every time a pilot
    is made, so a schema changed on disk is noticed; the encoder is built once per schema)."""
    schema = check_model(model_path, inputs, _extra(str(model_path)))
    vocab = schema.require_vocab(str(model_path))       # every time, whatever is cached
    key = (id(engine), schema.id)
    enc = _ENCODERS.get(key)
    if enc is None:
        enc = Encoder(engine, vocab=Vocab.from_dict(vocab))
        if enc.names != schema.names or enc.dim != schema.dim:
            raise SchemaError(f'{model_path}: planner/encode.py no longer gives the inputs of schema {schema.short()}')
        _ENCODERS[key] = enc
    return enc, schema


class ValuePlannerPilot(FixedPlannerPilot):
    def __init__(self, engine, own_deck=None, seed=0, model=None, width=8, depth=12, record=False, **opts):
        super().__init__(engine, own_deck, seed, None, width, depth, record, **opts)
        self.model_path = str(model)
        self.layers = _model(self.model_path)
        self.enc, self.schema = _encoder(engine, self.model_path, self.layers[0][0].shape[0])

    @property
    def policy_id(self):
        return f'value-planner:w{self.width}:d{self.depth}:{self.model_path}'

    def _value(self, s, me):
        if s.winner is not None:
            return WIN_VALUE if s.winner == me else -WIN_VALUE
        h = self.enc.position(s, me).astype(np.float64)
        Ws, bs = self.layers
        for i, (W, b) in enumerate(zip(Ws, bs)):
            h = h @ W + b
            if i < len(Ws) - 1:
                np.maximum(h, 0, out=h)
        return float(h[0])

    def snapshot(self):
        out = super().snapshot()
        out.update(track='value_planner', model=self.model_path, schema_id=self.schema.id)
        return out
