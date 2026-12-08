import tempfile
import unittest
from pathlib import Path

from opentab.automation import SheetAPI, script, parse_script, replay
from opentab.data import Project, Worksheet, parse_delimited, to_excel, parse_excel


class AutomationTests(unittest.TestCase):
    def test_header_paste_and_roundtrip(self):
        w=Worksheet.new('W',2,5)
        SheetAPI(w).paste(1,1,'Station\tVoltage\tVoltage\tC4\nA\t3\t4\tOK',True)
        self.assertEqual([w.custom_col_name(i) for i in range(4)],['Station','Voltage','Voltage (2)','C4'])
        self.assertEqual(w.cols[1].values[0],3)
        self.assertEqual(Project.from_json(Project([w]).to_json()).sheets[0].custom_col_name(3),'C4')

    def test_promote_not_automatic(self):
        w=Worksheet.new('W'); a=SheetAPI(w)
        a.paste(1,1,'Station\tSerial\nLCB\t"001\tA"')
        self.assertEqual(w.custom_col_name(0),''); a.promote_headings()
        self.assertEqual(w.cols[0].name,'Station'); self.assertEqual(w.cols[1].values[0],'001\tA')

    def test_promoted_numbers_are_selectable(self):
        w=Worksheet.new('W'); a=SheetAPI(w)
        a.paste(1,1,'Reading\tSerial\n12.5\t001\n13\t002');a.promote_headings()
        self.assertTrue(w.cols[0].numeric);self.assertEqual(w.cols[0].values[:2],[12.5,13])
        self.assertFalse(w.cols[1].numeric);self.assertEqual(w.cols[1].values[0],'001')

    def test_portable_and_atomic(self):
        w=parse_delimited('Station,Voltage\nB,4\nA,2','W')
        steps=[('sort',('Station',False)),('calculate',('Double','Voltage * 2')),('rename',('Voltage','Reading')),('set_cell',(1,'Reading','7'))]
        steps=parse_script(script(steps));w.cols.reverse(); new=replay(w,steps)
        self.assertEqual(new.cols[new.find('Double')].values[:2],[4,8]);self.assertEqual(new.cols[0].values[0],7)
        with self.assertRaisesRegex(ValueError,'Step 5'): replay(w,steps+[('sort',('Unknown',False))])
        self.assertEqual(w.cols[0].name,'Voltage');self.assertEqual(w.cols[0].values[0],4)

    def test_script_boundary(self):
        for expr in ['import sys','sheet.ws.clear()','sheet.sort(str(1))','open("file")','sheet.__getattribute__("ws")']:
            with self.assertRaises(ValueError): parse_script('def run(sheet):\n    '+expr)
        with self.assertRaises(ValueError): replay(Worksheet.new('W'),[('set_cell',(10**9,1,'1'))])

    def test_excel_text_not_formula(self):
        import openpyxl
        w=parse_delimited('=Header,Station,Station\n=Test,A,B','W')
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'data.xlsx';to_excel(w,path)
            b=openpyxl.load_workbook(path);self.assertEqual([b.active[x].data_type for x in ('A1','A2')],['s','s']);b.close()
            loaded=parse_excel(str(path))[0];self.assertEqual(loaded.cols[0].values[0],'=Test');self.assertEqual(loaded.cols[2].name,'Station (2)')

    def test_example_connector(self):
        from examples.plugins.test_log_connector import register
        actions={};register(actions.__setitem__);w=Worksheet.new('W');api=SheetAPI(w)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'log.tsv';path.write_text('Station\tReading\nLCB\t3');api.choose_file=lambda *_: str(path)
            next(iter(actions.values()))(api)
        self.assertEqual(w.col_label(0),'Station');self.assertEqual(w.cols[1].values[0],3)
