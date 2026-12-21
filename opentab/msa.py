"""Measurement-study planning and nominal attribute agreement, independent of Qt."""
from collections import Counter, defaultdict
from random import Random
from . import output as O
from .stats import beta_ppf
from .data import Worksheet
from .analysis.common import need, level_sort


def _labels(raw, n, what):
    if not raw.strip():
        return [str(i+1) for i in range(n)]
    labels = [v.strip() for v in raw.split(',')]
    need(len(labels) == n and all(labels), f'Enter {n} nonempty {what}, separated by commas.')
    need(len(set(labels)) == n, f'Duplicate {what} are not allowed.')
    return labels


def plan(attribute, options):
    n = options.get('items', 50 if attribute else 10)
    m = options.get('people', 3)
    t = options.get('trials', 2)
    low = 1 if attribute else 2
    need(all(type(x) is int for x in (n,m,t)), 'Counts must be integers.')
    need(2 <= n <= 10000 and low <= m <= 100 and low <= t <= 100, 'Invalid study dimensions.')
    need(n*m*t <= 100000, 'Reduce the design to at most 100,000 runs.')
    need(m*t > 1, 'Use multiple appraisers or trials.')
    people = _labels(options.get('names',''), m, 'names')
    items = _labels(options.get('ids',''), n, 'item IDs')
    refs = options.get('standards','').strip() if attribute else ''
    standards = [v.strip() for v in refs.split(',')] if refs else [''] * n
    need(not refs or (len(standards)==n and all(standards)), 'Supply one standard per item, in item ID order.')
    mode = options.get('order','within')
    need(mode in ('within','all','fixed'), 'Unknown run order.')
    rng = Random(options.get('msa_seed'))
    runs = []
    for trial in range(t):
        operators = list(range(m))
        if mode == 'within' and options.get('shuffle_people'):
            rng.shuffle(operators)
        for op in operators:
            seq = list(range(n))
            if mode == 'within':
                rng.shuffle(seq)
            for i in seq:
                runs.append((trial, op, i))
    if mode == 'all':
        rng.shuffle(runs)
    title = 'Attribute Agreement' if attribute else 'Gage R&R'
    ws = Worksheet(options.get('msa_name','').strip() or title)
    if options.get('std_order'):
        ws.add_named('StdOrder', True, [(tr*m+o)*n+i+1 for tr,o,i in runs])
    ws.add_named('RunOrder', True, list(range(1,len(runs)+1)))
    ws.add_named('Appraisers' if attribute else 'Operators', False, [people[o] for _,o,_ in runs])
    ws.add_named('Trials', True, [tr+1 for tr,_,_ in runs])
    ws.add_named('Test Items' if attribute else 'Parts', False, [items[i] for _,_,i in runs])
    if attribute:
        ws.add_named('Results', False, ['']*len(runs))
        ws.add_named('Standards', False, [standards[i] for _,_,i in runs])
        note = 'Enter one rating per run in Results. Keep Standards hidden from appraisers during data collection. Then run Attribute Agreement Analysis.'
    else:
        ws.add_named('Measurements', True, [None]*len(runs))
        note = 'Enter one numeric reading per run in Measurements. Then run Gage R&R Study (Crossed).'
    return title+' Worksheet', [O.Stats([('Items',str(n)),('People',str(m)),('Trials',str(t)),('Runs',str(len(runs)))]), O.Note(note)], ws


def interval(k,n,confidence):
    """Exact binomial bounds, one-sided at 0 and 100 percent agreement."""
    tail = (1-confidence/100) / (1 if k in (0,n) else 2)
    lo = 0 if not k else beta_ppf(tail,k,n-k+1)
    hi = 1 if k==n else beta_ppf(1-tail,k+1,n-k)
    return 100*lo, 100*hi


def fleiss(matrix):
    n, m = len(matrix), len(matrix[0])
    if m < 2:
        return None
    totals = Counter()
    pairs = 0
    for row in matrix:
        counts = Counter(row)
        totals.update(counts)
        pairs += sum(v*(v-1) for v in counts.values())
    observed = pairs/(n*m*(m-1))
    expected = sum((v/(n*m))**2 for v in totals.values())
    return (observed-expected)/(1-expected) if expected < 1 else None


def _vs_standard(matrix, refs):
    # Average the two-rater Fleiss coefficients for each trial against the reference.
    ks = [fleiss(list(zip(column, refs))) for column in zip(*matrix)]
    return None if None in ks else sum(ks)/len(ks)


def category_values(ws, c):
    # Keep the chooser and analysis identical, including numeric zero and text IDs.
    if ws.cols[c].numeric:
        return ['' if v is None else str(v).removesuffix('.0') for v in ws.num_opt(c)]
    return [(v or '').strip() for v in ws.cats(c)]


def good_choices(ws, p):
    if not p.a or not p.b:
        return []
    standards = set(category_values(ws, p.b[0])) - {''}
    if not standards:
        return []
    return level_sort(standards | (set(category_values(ws, p.a[0])) - {''}))


def _classification_report(records, refs, people, good):
    levels = (set(refs.values()) | {r for _, _, _, r in records})
    need(len(levels) == 2 and good in levels,
         'Choose a valid good value from the two rating categories.')
    bad = next(v for v in levels if v != good)
    # Rows count individual decisions, not unanimous item-level matches.
    counts = defaultdict(Counter)
    for person, item, _, result in records:
        for key in (None, person):
            counts[key][refs[item], result] += 1
    rows = []
    chart = O.PlotSpec(f'Misclassification rates · Good = {good}', 'Appraiser', 'Error rate (%)')
    chart.legend = True
    series = [[], []]
    for x, key in enumerate([None, *people], 1):
        label = 'Overall' if key is None else key
        chart.x_ticks.append((x, label))
        c = counts[key]
        row = [label]
        for j, (actual, decision) in enumerate(((bad, good), (good, bad))):
            wrong = c[actual, decision]
            total = wrong + c[actual, actual]
            rate = 100 * wrong / total if total else None
            row.extend([f'{wrong}/{total}', 'N/A' if rate is None else f'{rate:.2f}%'])
            if rate is not None:
                series[j].append((x + (-.19 if j == 0 else .19), rate, .34))
        rows.append(row)
    for j, name in enumerate(('False accept', 'False reject')):
        if series[j]:
            chart.items.append(O.Bars(name, series[j], O.DANGER if j == 0 else O.series(0)))
    return [O.Heading('Misclassification by appraiser'),
            O.table(['Appraiser','Accepted / bad','False accept','Rejected / good','False reject'], rows),
            O.Note(f'Good: {good}. Not acceptable: {bad}. False accept = rated {good} among known {bad}. '
                   f'False reject = rated {bad} among known {good}. N/A means no ratings with that standard.'),
            chart]


def _rate(k, n):
    # Round half up, including 1/16 = 6.25% -> 6.3% on the summary.
    return f'{((2000*k + n)//(2*n))/10:.1f}%' if n else 'N/A'


def _observed_report(cells, records, refs, people, good, confidence, irregular):
    repeated = Counter()
    mixed = Counter()
    for (_, person), ratings in cells.items():
        if len(ratings) > 1:
            for key in (None, person):
                repeated[key] += 1
                mixed[key] += len(set(ratings.values())) > 1
    rows = [[key if key is not None else 'Overall', str(repeated[key]), str(mixed[key]),
             _rate(mixed[key], repeated[key])] for key in [None, *people]]
    out = []
    if refs:
        mistakes = Counter()
        totals = Counter()
        by_item = Counter()
        wrong_item = Counter()
        for a,i,t,r in records:
            wrong = r != refs[i]
            by_item[i] += 1
            wrong_item[i] += wrong
            for key in [('Overall','All'), ('Appraiser',a), ('Trial',t), ('Standard',refs[i]),
                        ('Appraiser / standard',(a,refs[i]))]:
                totals[key] += 1
                mistakes[key] += wrong
        errors = mistakes['Overall','All']
        n = len(records)
        summary = [('Accuracy', _rate(n-errors,n)), ('Error rate',_rate(errors,n))]
        if good is not None:
            other = next(v for v in ({r for *_,r in records} | set(refs.values())) if v != good)
            for actual, decision in ((good,other),(other,good)):
                key = ('Standard',actual)
                summary.append((f'{actual} rated {decision}',_rate(mistakes[key],totals[key])))
        summary.append(('Mixed ratings',_rate(mixed[None],repeated[None])))
        out.append(O.Stats(summary))
        chart = O.PlotSpec('Accuracy by appraiser', 'Appraiser', 'Accuracy (%)')
        bars = []
        for x,a in enumerate(people,1):
            key = ('Appraiser',a)
            pct = 100*(1-mistakes[key]/totals[key])
            chart.x_ticks.append((x,a))
            bars.append((x,pct,.55))
            chart.items.append(O.TextItem(x,pct,_rate(totals[key]-mistakes[key],totals[key]),O.MUTED))
        chart.items.extend([O.Bars('',bars,O.series(0)),O.HLine('Overall '+_rate(n-errors,n),100*(n-errors)/n,O.MUTED,True)])
        chart.legend = True
        out.append(chart)
        for group in ('Appraiser','Standard','Trial','Appraiser / standard'):
            plot = O.PlotSpec(f'Accuracy by {group.lower()} · {confidence:g}% CI','Accuracy (%)',group)
            pts = []
            keys = [key for key in totals if key[0]==group]
            if group == 'Trial':
                keys = [(group,t) for t in level_sort([v for _,v in keys])]
            else:
                keys.sort(key=lambda key:key[1])
            if len(keys)>50:
                out.append(O.Note(f'{group}: see accuracy table for all {len(keys)} levels.'))
                continue
            for y,key in enumerate(reversed(keys),1):
                v = key[1]
                label = ' / '.join(v) if isinstance(v,tuple) else v
                total = totals[key]
                correct = total-mistakes[key]
                lo,hi = interval(correct,total,confidence)
                plot.y_ticks.append((y,label))
                plot.items.append(O.Line('',[(lo,y),(hi,y)],O.series(0)))
                pts.append((100*correct/total,y))
            plot.height = max(280, 100+30*len(keys))
            plot.items.append(O.Points('Accuracy',pts,O.series(0),5))
            out.append(plot)
        out.append(O.Note('Intervals describe individual ratings using exact binomial limits; repeated ratings may be correlated.'))
        bad = sorted((i for i in by_item if wrong_item[i]),key=lambda i:-wrong_item[i]/by_item[i])
        if bad:
            out.extend([O.Heading('Misclassified items'),O.table(['Test item','Standard','Errors','Ratings','Error rate'],
                        [[i,refs[i],str(wrong_item[i]),str(by_item[i]),_rate(wrong_item[i],by_item[i])] for i in bad])])
        mix = Counter(refs.values())
        out.append(O.Note('Mix of unique items: '+', '.join(f'{v}: {k}/{len(refs)} ({_rate(k,len(refs))})' for v,k in mix.items())))
    out.extend([O.Heading('Mixed ratings'),O.table(['Appraiser','Repeated items','Rated both ways','Mixed rate'],rows),
                O.Note('Only appraiser–item pairs with multiple ratings count toward the mixed rate. N/A means no repeats.')])
    if irregular:
        out.append(O.Note('Unequal trial coverage: every recorded rating is counted once. Balanced-study agreement tables and kappa are omitted.'))
    return out


def analyze(ws, p, trial=None, good=None):
    need(p.a and p.c is not None and p.d is not None, 'Select results, test items and appraisers.')
    cols = [p.a[0], p.c, p.d]
    standard = p.b[0] if p.b else None
    selected = cols + [c for c in (trial, standard) if c is not None]
    need(all(0 <= c < len(ws.cols) for c in selected) and len(set(selected))==len(selected),
         'Select different valid columns for each role.')
    need(0 < p.conf < 100, 'Confidence must be between 0 and 100%.')
    data = {c:category_values(ws,c) for c in selected}
    cells = defaultdict(dict)
    refs = {}
    records = []
    for i in range(ws.used_rows()):
        if not any(data[c][i] for c in selected):
            continue
        result, item, person = (data[c][i] for c in cols)
        need(result and item and person, f'Row {i+1}: missing result, test item or appraiser.')
        cell = cells[item,person]
        tr = data[trial][i] if trial is not None else str(len(cell)+1)
        need(tr and tr not in cell, f'Row {i+1}: blank or duplicate trial for {item} / {person}.')
        cell[tr] = result
        if standard is not None:
            ref = data[standard][i]
            if ref:
                need(refs.setdefault(item,ref)==ref, f'Inconsistent standards for item {item}.')
        records.append((person,item,tr,result))
    items = level_sort([i for i,_ in cells])
    people = level_sort([a for _,a in cells])
    need(len(items)>=2,'At least two rated test items are required.')
    trials = level_sort([t for _,_,t,_ in records])
    trial_set = set(trials)
    balanced = (len(cells)==len(items)*len(people) and
                all(cell.keys()==trial_set for cell in cells.values()))
    need(not refs or len(refs)==len(items),'Provide a standard for every item or clear the Standards selection.')
    need(len(records)>len(items) or refs,'Select a standard or supply more than one rating per item.')
    n = len(items)
    blocks = [O.Stats([('Test items',str(n)),('Appraisers',str(len(people))),('Trials',str(len(trials))),('Ratings',str(len(records)))])]
    if trial is None:
        blocks.append(O.Note('Trial numbers inferred from row order within each item and appraiser.'))
    if good is not None:
        need(refs, 'Known standards are required for false accept and false reject rates.')
        good = str(good).strip()
        classification = _classification_report(records, refs, people, good)
    if not balanced or good is not None:
        blocks.extend(_observed_report(cells, records, refs, people, good, p.conf, not balanced))
    if good is not None:
        blocks.extend(classification)
    if not refs:
        blocks.append(O.Note('No standards supplied. Agreement measures consistency, not accuracy.'))
    else:
        counts = Counter()
        errors = Counter()
        for a,i,t,r in records:
            for key in [('Overall','All'),('Appraiser',a),('Trial',t),('Standard',refs[i]),('Appraiser / standard',a+' / '+refs[i])]:
                counts[key]+=1
                errors[key]+= r!=refs[i]
        rows = [[g,v,str(total),str(errors[g,v]),f'{100*(total-errors[g,v])/total:.2f}%',f'{100*errors[g,v]/total:.2f}%'] for (g,v),total in counts.items()]
        blocks.extend([O.Heading('Accuracy per rating'),O.table(['Grouping','Level','Ratings','Errors','Accuracy','Error rate'],rows)])
    if not balanced:
        # Do not synthesize missing trials, truncate retests, or feed ragged rows to Fleiss.
        return 'Attribute Agreement Analysis', blocks, None
    matrices = {a:[[cells[i,a][t] for t in trials] for i in items] for a in people}
    pooled = [[cells[i,a][t] for a in people for t in trials] for i in items]
    def report(title, groups, compare=False, chart=False):
        rows=[]
        plot=O.PlotSpec(title, 'Appraiser', 'Agreement (%)')
        points=[]
        for x,(a,matrix) in enumerate(groups.items(),1):
            if compare:
                target = [refs[i] for i in items]
                matched=sum(all(r==ref for r in row) for row,ref in zip(matrix,target))
                kappa=_vs_standard(matrix,target)
            else:
                matched=sum(len(set(row))==1 for row in matrix)
                kappa=fleiss(matrix)
            pct=100*matched/n
            lo,hi=interval(matched,n,p.conf)
            rows.append([a,str(n),str(matched),f'{pct:.2f}%',f'{lo:.2f}–{hi:.2f}%', 'N/A' if kappa is None else f'{kappa:.4f}'])
            plot.x_ticks.append((x,a))
            plot.items.append(O.Line('',[(x,lo),(x,hi)],O.DANGER))
            points.append((x,pct))
        blocks.extend([O.Heading(title),O.table(['Appraiser','Items','Matched','Agreement',f'{p.conf:g}% CI','Fleiss κ'],rows)])
        if chart:
            plot.items.append(O.Points('Agreement',points,O.series(0),5))
            blocks.append(plot)
    blocks.append(O.Note('Item agreement requires every included rating to match. Lines show exact confidence intervals. κ is undefined when expected agreement is 100%.'))
    if len(trials)>1:
        report('Within Appraisers',matrices,chart=True)
    if len(people)>1:
        report('Between Appraisers',{'All':pooled})
    if refs:
        report('Each Appraiser vs Standard',matrices,True,True)
        if len(people)>1:
            report('All Appraisers vs Standard',{'All':pooled},True)
    issues=[]
    for item,row in zip(items,pooled):
        wrong=sum(r!=refs[item] for r in row) if refs else None
        if len(set(row))>1 or wrong:
            issues.append([item,refs.get(item,'—'),', '.join(f'{r}: {k}' for r,k in Counter(row).items()),str(wrong) if refs else '—'])
    if issues:
        blocks.extend([O.Heading('Items requiring review'), O.table(['Item','Standard','Rating counts','Errors'],issues)])
    return 'Attribute Agreement Analysis',blocks,None
