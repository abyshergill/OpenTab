import os
import unittest
from importlib.util import find_spec
from random import Random
from opentab import msa, output as O, plotting, theme
from opentab.analysis import AnalysisError, Params, Kind
from opentab.assistant_workflows import ASSISTANT_TOPICS, run_assistant_branch as run
from opentab.data import Worksheet


def plan(key='attribute_plan', **args):
    return run(key, Worksheet.new('original'), Params(), args)[2]


def table_after(blocks, title):
    for j, block in enumerate(blocks):
        if isinstance(block, O.Heading) and block.text == title:
            return blocks[j+1].rows
    raise AssertionError(title)


class TestMSA(unittest.TestCase):
    def test_paths(self):
        self.assertEqual({b.key for b in ASSISTANT_TOPICS['msa'].branches},
                         {'gage_rr','gage_plan','gage_bias','attribute_plan','attribute_analysis'})
        self.assertEqual(plan().used_rows(),300)
        self.assertEqual(plan('gage_plan').used_rows(),60)

    def test_randomization(self):
        for mode in ['fixed','within','all']:
            args=dict(order=mode, msa_seed=123, shuffle_people=True, std_order=True,
                      people=2, names='A,B', items=3, ids='01,02,03', standards='P,F,P')
            w=plan(**args)
            self.assertEqual(w, plan(**args))
            col=lambda name:w.cats(w.find(name))
            self.assertEqual(sorted(map(int,col('StdOrder'))),list(range(1,13)))
            self.assertEqual(len(set(zip(col('Test Items'),col('Appraisers'),col('Trials')))),12)
            self.assertEqual(col('Standards'),['F' if i=='02' else 'P' for i in col('Test Items')])
            if mode=='fixed': self.assertEqual(col('RunOrder'),col('StdOrder'))
            if mode=='within':
                for i in range(0,12,3): self.assertEqual(len(set(col('Appraisers')[i:i+3])),1)

    def test_crossed(self):
        w=plan('gage_plan',msa_seed=4)
        p=Params.new(Kind.GageRR)
        p.a,p.c,p.d=[w.find('Measurements')],w.find('Parts'),w.find('Operators')
        random=Random(99)
        for i in range(w.used_rows()):
            w.cols[p.a[0]].values[i]=float(w.cols[p.c].values[i])+random.gauss(0,.1)
        _,blocks,_=run('gage_rr',w,p)
        self.assertTrue(any(isinstance(b,O.Heading) and 'ANOVA' in b.text for b in blocks))

    def test_bounds(self):
        for k,lo,hi in [(50,94.18,100),(46,80.77,97.78),(37,59.66,85.37),(0,0,5.82)]:
            self.assertEqual(tuple(round(v,2) for v in msa.interval(k,50,95)),(lo,hi))
        self.assertAlmostEqual(msa.fleiss(['AA','AB','BB']),1/3)
        self.assertIsNone(msa.fleiss(['AA','AA']))

    def setUp(self):
        self.ws=plan(order='fixed',items=3,people=2,standards='P,F,P')
        self.p=Params(a=[4],c=3,d=1,b=[5])
        self.ws.cols[4].values[:12]=list('PFPPFPPFPFFP')

    def results(self):
        return run('attribute_analysis',self.ws,self.p,dict(trial_col=2))[1]

    def test_agreement(self):
        b=self.results()
        self.assertEqual(table_after(b,'Accuracy per rating')[0][4],'91.67%')
        self.assertEqual(table_after(b,'Within Appraisers')[0][3],'100.00%')
        for title in ['Between Appraisers','All Appraisers vs Standard']:
            self.assertEqual(table_after(b,title)[0][3],'66.67%')
        self.assertEqual(table_after(b,'Each Appraiser vs Standard')[1][3],'66.67%')
        plots=[plot for plot in b if isinstance(plot,O.PlotSpec)]
        self.assertEqual(len(plots),2)
        for plot in plots:
            self.assertIn('<svg', plotting.spec_to_svg(plot,theme.DARK))

    def test_good_value_rates(self):
        def report(value):
            blocks=run('attribute_analysis',self.ws,self.p,dict(trial_col=2,good_value=value))[1]
            chart=next(b for b in blocks if isinstance(b,O.PlotSpec) and b.title.startswith('Misclassification'))
            self.assertIn('False accept',plotting.spec_to_svg(chart,theme.LIGHT))
            self.assertIn('False reject',plotting.spec_to_svg(chart,theme.DARK))
            self.assertEqual(table_after(blocks,'Accuracy per rating')[0][4],'91.67%')
            return table_after(blocks,'Misclassification by appraiser')
        self.assertEqual(msa.good_choices(self.ws,self.p),['F','P'])
        self.assertEqual(report('P')[0],['Overall','0/4','0.00%','1/8','12.50%'])
        self.assertEqual(report('P')[2][-1],'25.00%')
        self.assertEqual(report('F')[0],['Overall','1/8','12.50%','0/4','0.00%'])
        with self.assertRaises(AnalysisError): report('Unknown')

    def test_numeric_zero_and_absent_class(self):
        for c in (4,5):
            self.ws.cols[c].numeric=True
            self.ws.cols[c].values[:12]=[0.0]*12
        self.ws.cols[4].values[0]=1.0
        self.assertEqual(msa.good_choices(self.ws,self.p),['0','1'])
        blocks=msa.analyze(self.ws,self.p,2,0)[1]
        self.assertEqual(table_after(blocks,'Misclassification by appraiser')[0],
                         ['Overall','0/0','N/A','1/12','8.33%'])
        self.p.b=[]
        self.assertEqual(msa.good_choices(self.ws,self.p),[])
        with self.assertRaises(AnalysisError): msa.analyze(self.ws,self.p,2,0)

    def test_no_standard(self):
        self.p.b=[]
        b=self.results()
        self.assertFalse(any(isinstance(r,O.Heading) and 'Standard' in r.text for r in b))
        self.assertEqual(table_after(b,'Between Appraisers')[0][2],'2')

    def test_global_trial_ids_and_one_retest(self):
        rows=[]
        for t,a in enumerate(['A','B','C'],1):
            for i in range(6):
                ref='FAIL' if i==5 else 'PASS'
                result='FAIL' if i==4 and a=='A' else ref
                rows.append((a,t,str(i),result,ref))
        rows.append(('A',4,'4','PASS','PASS'))
        w=Worksheet.from_columns('Retest',[(name,j==1,[r[j] for r in rows])
            for j,name in enumerate(['Appraisers','Trials','Test Items','Results','Standards'])])
        p=Params(a=[3],b=[4],c=2,d=0)
        def evaluate(trial=1):
            return run('attribute_analysis',w,p,dict(trial_col=trial,good_value='PASS'))[1]
        blocks=evaluate()
        self.assertEqual(dict(blocks[0].items)['Trials'],'4')
        self.assertEqual(dict(blocks[1].items),{'Accuracy':'94.7%', 'Error rate':'5.3%',
            'PASS rated FAIL':'6.3%', 'FAIL rated PASS':'0.0%', 'Mixed ratings':'100.0%'})
        self.assertEqual(table_after(blocks,'Mixed ratings')[0],['Overall','1','1','100.0%'])
        self.assertEqual(table_after(blocks,'Misclassified items')[0][-1],'25.0%')
        self.assertEqual(table_after(blocks,'Accuracy per rating')[0][2:4],['19','1'])
        self.assertEqual(next(dict(b.items) for b in evaluate(None) if isinstance(b,O.Stats) and "Accuracy" in dict(b.items)),dict(blocks[1].items))
        self.assertFalse(any(isinstance(b,O.Heading) and b.text=='Between Appraisers' for b in blocks))
        w.cols[1].values[18]=1
        with self.assertRaisesRegex(AnalysisError,'duplicate trial'): evaluate()
        w.cols[1].values[18]=4
        w.cols[4].values[18]='FAIL'
        with self.assertRaisesRegex(AnalysisError,'Inconsistent standards'): evaluate()

    def test_invalid_inputs(self):
        for col,value in [(2,2),(5,'Wrong'),(4,'')]:
            with self.subTest(col=col):
                original=self.ws.cols[col].values[0]
                self.ws.cols[col].values[0]=value
                with self.assertRaises(AnalysisError): self.results()
                self.ws.cols[col].values[0]=original
        with self.assertRaises(AnalysisError):plan(names='A,A,B')
        with self.assertRaises(AnalysisError):plan(items=10000,trials=100)

    @unittest.skipUnless(find_spec('PyQt6'),'PyQt6 unavailable')
    def test_dialog(self):
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        from PyQt6.QtWidgets import QApplication,QWidget
        from opentab.ui.assistant import AssistantDialog
        app=QApplication.instance() or QApplication([])
        host=QWidget();host.pal=theme.LIGHT;host.ws=lambda:self.ws
        dlg=AssistantDialog(host,'msa')
        for idx,b in enumerate(dlg.topic.branches):
            dlg._select_branch(idx)
            if b.key.endswith('_plan'):
                self.assertEqual(dlg.plan_controls['trials'](),2)
            elif b.key=='attribute_analysis':
                self.assertEqual(dlg.p.a,[4]);self.assertEqual(dlg.trial_column.currentData(),2)
                self.assertTrue(dlg.good_value.isEnabled())
                dlg._execute()
                self.assertIn('acceptable',dlg.err_label.text())
                dlg.good_value.setCurrentIndex(dlg.good_value.findData('P'))
                dlg._refresh_slots()
                self.assertEqual(dlg.good_value.currentData(),'P')
                dlg.p.b=[]
                dlg._refresh_slots()
                self.assertFalse(dlg.good_value.isEnabled())
        dlg.reject()
