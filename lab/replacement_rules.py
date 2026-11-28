"""Explicit self-replacements choose their branch before instructions (6.5.6)."""
import re
import lab


def compile_replacement(a):
    from rules_catalog import compile_effect,condition,effect
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    if a['type']=='static':
        if text=='If this character would be banished, put them into your inkwell facedown and exerted instead.':
            return {'static':'banish_replacement','destination':'inkwell','exerted':True}
        return None
    if a['type']!='action':
        return None
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    m=re.fullmatch(r'(.+?\.) If (.+?), (.+?) instead\.',body)
    if m and (predicate:=condition(m[2])):
        original=compile_effect({'type':'action','effect':m[1]})
        replacement=compile_effect({'type':'action','effect':m[3]+'.'})
        if original and replacement and len(original['operations'])==1:
            branch=lambda program: [{'op':'optional','operations':program['operations']}] if program['optional'] else program['operations']
            return effect('action',[{'op':'if','predicate':predicate,'then':branch(replacement),'else':branch(original)}],optional)
    return None
