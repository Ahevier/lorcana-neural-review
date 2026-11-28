"""Mandatory choice requirements, derived from official 6.1.3 and 6.7.3.

Requirements apply after all ordinary limiters have produced a legal pool. For
an up-to-N choice, they constrain the completed selection rather than removing
every other card from the initial pool. Two copies require choosing one copy
(6.7.3, example B). Non-chosen effects and fixed references bypass this layer.
"""
import lab


TARGET_STATIC_RULES={'target_requirement'}


def compile_target_rule(a):
    if a.get('type')=='static' and lab.clean(a.get('effect',''))=='Opponents must choose this character for actions and abilities if able.':
        return {'static':'target_requirement','chooser':'opponent','required':'self'}
    return None


class TargetMixin:
    def required_target_ids(self,s,pool,chooser):
        """Eligible requirement sources within an already legal complete pool."""
        eligible=set(pool)
        required=set()
        for owner,player in enumerate(s.players):
            if owner==chooser:
                continue
            for b in player.board:
                if b.uid not in eligible:
                    continue
                for rule in self.cards[b.card].get('statics',[]):
                    if rule.get('static')!='target_requirement' or rule.get('chooser')!='opponent' or rule.get('required')!='self':
                        continue
                    if rule.get('condition') and not self.condition_holds(s,rule['condition'],owner,b.uid):
                        continue
                    required.add(b.uid)
                    break
        return required

    def filter_required_targets(self,s,pool,chooser):
        """Apply a requirement to one choice, retaining ordinary pool order."""
        required=self.required_target_ids(s,pool,chooser)
        return [uid for uid in pool if uid in required] if required else list(pool)

    def required_group_choices(self,s,pool,chooser,chosen,maximum,canonical=True):
        """Return (legal next IDs, may finish), preserving canonical set order."""
        maximum=max(0,maximum)
        required=self.required_target_ids(s,pool,chooser) if maximum else set()
        satisfied=not required or bool(required & set(chosen))
        last=chosen[-1] if chosen else -1
        remaining=[uid for uid in pool if (not canonical or uid>last) and uid not in chosen]
        if len(chosen)>=maximum:
            return [],satisfied
        candidates=[]
        for uid in remaining:
            # A partial selection is legal only if it can still be completed.
            if satisfied or uid in required or len(chosen)+1<maximum and any(other!=uid and other not in chosen and (not canonical or other>uid) for other in required):
                candidates.append(uid)
        return candidates,satisfied
