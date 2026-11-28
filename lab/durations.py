"""Applied modifiers and their explicit expiry boundaries (rules 6.1.13)."""
from copy import deepcopy

class DurationMixin:
    def settle_keywords(self,s):
        # 8.1.2: a shorter-lived duplicate of a non-stacking keyword ceases
        # to exist; it must not reappear when the longer-lived grant goes away.
        nonstack={'Evasive','Rush','Ward','Support','Alert','Reckless','Bodyguard','Adventurous','Singer'}
        # When a row ends within its turn: the start of the turn, its Ready step, the end of a
        # challenge in it ("this challenge", 6.1.13: the challenge ends before the turn does), the
        # end of the turn. A "this challenge" row raised KeyError here (D22).
        moments={'start':0,'ready':1,'challenge':2,'end':3}
        end_of_turn=(s.turn,moments['end'])
        def expiry(row):
            if row['expires_phase']=='source':
                return (float('inf'),0)
            return (row['expires_turn'],moments[row['expires_phase']])
        for player in s.players:
          for b in player.board:
            permanent=set(self.cards[b.card]['keywords']) & nonstack
            # 6.1.13.1: a static that applies "during your turn" (Robin Hood -
            # Unrivaled Archer's GOOD SHOT) has a duration, so it is not
            # indefinite (6.4.1): its keyword lasts until this turn ends.
            # "While" statics stay with the indefinite ones: 6.1.13.5 gives them
            # no end to compare, and the rules leave it open (RULES-CHECK B34).
            during=set()
            for row in self._continuous(s,b,keyword='*'):
                if 'expires_turn' not in row:
                    keys=set(row.get('keywords',{})) & nonstack
                    if (row.get('condition') or {}).get('kind') in ('your_turn','opponent_turn'):
                        during.update(keys)
                    else:
                        permanent.update(keys)
            for key in nonstack:
                rows=[r for r in self.timed_for(s,b) if key in r.get('keywords',{})]
                if key in permanent:
                    b.granted.pop(key,None)
                    for row in rows:
                        # Another indefinite grant is not a shorter duration.
                        # Its particular source may outlast this printed/aura
                        # provider, so do not erase the independent grant.
                        if row['expires_phase']!='source':
                            row['keywords'].pop(key,None)
                    continue
                if key in during:
                    # An applied grant that ends by the end of this turn ceases to
                    # exist (ending with the turn too: open, B34, kept as before);
                    # one that lasts longer (Stand Out: "until the start of your
                    # next turn", 6.1.13.3) is the longer duration and applies.
                    b.granted.pop(key,None)
                    for row in rows:
                        if row['expires_phase']!='source' and expiry(row)<=end_of_turn:
                            row['keywords'].pop(key,None)
                    rows=[row for row in rows if key in row['keywords']]
                if not rows:
                    continue
                longest=max(rows,key=expiry)
                for row in rows:
                    if expiry(row)<expiry(longest):
                        row['keywords'].pop(key,None)
                if key in b.granted:
                    if expiry(longest)>=end_of_turn:
                        b.granted.pop(key,None)
                    else:
                        longest['keywords'].pop(key,None)

    def add_timed(self,s,owner,target,operation):
        duration=operation.get('duration','this_turn')
        next_owner=s.turn+(2 if s.active==owner else 1)
        target_owner,_=self.find(s,target.uid)
        next_target=s.turn+(2 if s.active==target_owner else 1)
        # A keyword the card can't gain isn't granted (B03: checked when the card gains it, reading
        # (A), which both engines keep). A row "during their next turn" gives nothing before that
        # turn (6.1.13.1), so the card gains its keywords only when the row starts applying, and
        # they are checked then (`start_waiting_rows`), not now (D15).
        waiting=duration=='target_next_turn'
        row={'target':target.uid,'changes':deepcopy(operation.get('changes',{})),
             'keywords':{k:v for k,v in operation.get('keywords',{}).items() if waiting or not self.rule_restricted(s,target,'gain_'+k)},'restrictions':operation.get('restrictions',{}),
             'permissions':operation.get('permissions',{}),'classifications':list(operation.get('classifications',[])),'owner':owner}
        if operation.get('singing_bonus'):
            row['singing_bonus']=operation['singing_bonus']
        if operation.get('effects'):
            row.update(effects=deepcopy(operation['effects']),grant_id=s.next_group)
            s.next_group+=1
        if duration=='this_turn':
            row.update(expires_phase='end',expires_turn=s.turn)
        elif duration=='next_start':
            row.update(expires_phase='start',expires_turn=next_owner)
        elif duration=='next_end':
            row.update(expires_phase='end',expires_turn=next_owner)
        elif duration=='target_next_turn':
            row.update(expires_phase='end',expires_turn=next_target,active_turn=next_target)
        elif duration=='target_next_ready':
            row.update(expires_phase='ready',expires_turn=next_target,active_turn=next_target,active_phase='ready')
        elif duration=='this_challenge':
            row.update(expires_phase='challenge',expires_turn=s.turn)
        elif duration=='while_source':
            _,source=self.find(s,operation.get('source_uid'))
            if source is None or source.card.instance!=operation.get('source_instance'):
                return
            row.update(expires_phase='source',expires_turn=s.turn,
                       source_uid=source.uid,source_instance=source.card.instance)
        else:
            raise RuntimeError('Unknown duration: '+duration)
        s.timed.append(row)

    def start_waiting_rows(self,s):
        """The rows "during their next turn" waiting for this turn start applying (3.2.1.2).

        Rule 6.1.13.1: such an effect "applies only ... within a specific period listed after the
        word 'during'", so the card gains the row's keywords only now, and a keyword it can't gain
        now is left out now (B03 reading (A), checked when the keyword is gained, which both engines
        keep). `add_timed` used to check when the effect resolved, a turn early: a "can't gain"
        rule gone by this turn still took the keyword away, and one that arrived since didn't (D15).
        Called by `finish_ready_step` as the readying ends; no Core card reaches it (Core's
        next-turn grants give Reckless or Adventurous, its "can't gain" rules Evasive and Rush).
        """
        for row in s.timed:
            if row.get('active_turn')!=s.turn or row.get('active_phase')=='ready' or not row.get('keywords'):
                continue
            _,b=self.find(s,row['target'])
            if b is None:
                continue
            row['keywords']={k:v for k,v in row['keywords'].items() if not self.rule_restricted(s,b,'gain_'+k)}

    def timed_for(self,s,b):
        for row in s.timed:
            if self.resolve_uid(s,row['target'])!=b.uid:
                continue
            if row.get('expires_phase')=='source':
                _,source=self.find(s,row['source_uid'])
                if source is None or source.card.instance!=row['source_instance']:
                    continue
            if row.get('active_turn') and row['active_turn']!=s.turn:
                continue
            if row.get('active_turn') and row.get('active_phase')!='ready' and not self.turn_effects_active(s):
                continue
            if row.get('active_phase') and row['active_phase']!=s.starting_stage:
                continue
            yield row

    def expire_timed(self,s,phase):
        s.timed=[r for r in s.timed if not (r['expires_phase']==phase and r['expires_turn']<=s.turn)]

    def end_source_durations(self,s,source_uid,source_instance):
        """A physical source leaving/being covered ends its duration forever.

        Call after taking departure snapshots, before that source leaves play.
        Query-time filtering alone would incorrectly restore old effects when a
        Shift card uncovers the physical source later (6.1.13.5/7.1.6).
        """
        s.timed=[row for row in s.timed if not (row.get('expires_phase')=='source'
                 and row.get('source_uid')==source_uid and row.get('source_instance')==source_instance)]

    def restricted(self,s,b,key):
        return self.rule_restricted(s,b,key) or any(r.get('restrictions',{}).get(key) or key=='ready' and s.starting_stage=='ready'
                   and r.get('restrictions',{}).get('ready_start') for r in self._continuous(s,b))

    def permitted(self,s,b,key):
        return self.rule_permitted(s,b,key) or any(r.get('permissions',{}).get(key) for r in self._continuous(s,b))
