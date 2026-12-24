import sys, types, unittest, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.modules.setdefault('creopyson', types.ModuleType('creopyson'))
import creo_assembly_mass_report as m
from openpyxl import Workbook, load_workbook
class Tests(unittest.TestCase):
    def test_priority(self):
        rules={'FASTENER':['NAS'],'A':{'index_prefixes':['0.1']},'B':{'index_prefixes':['0.1.2.']}}
        self.assertEqual(m.classify_model('NAS.PRT',rules,'0.1.2.3'),'B')
        self.assertEqual(m.classify_model('NAS.PRT',rules,'0.10.2'),'FASTENER')
        self.assertEqual(m.classify_model('X',{'A':{'index_prefixes':['2.3']}},'0.1.2.3'),'OTHER')
    def test_validation(self):
        for bad in [['Name','Name'],['bogus'],'Name']:
            with self.assertRaises(ValueError): m.resolve_column_order(bad)
    def test_workbook(self):
        settings=m.Settings(column_order=['Material','Name','Warnings','Total Mass','Qty','Index'])
        md=m.ModelMetadata('X.PRT','PART',material='STEEL',density=7.8)
        row=m.GroupRow(['0.1'],'X.PRT','PART','TOP.ASM','0','TOP.ASM',1,2,1,2,1,'OTHER',md,['TEST'])
        wb=Workbook();m.write_bom_sheet(wb,'BOM Hierarchy',[row],'kg',settings)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.xlsx';wb.save(p);ws=load_workbook(p)['BOM Hierarchy']
            self.assertEqual([c.value for c in ws[1]][:6],settings.column_order)
            self.assertEqual(ws['A2'].value,'STEEL');self.assertEqual(ws['D2'].value,2)
            self.assertEqual(ws['D2'].number_format,'0.000000');self.assertEqual(ws['C2'].fill.fgColor.rgb,'00FFF2CC')
            self.assertEqual(ws.max_column,25)
if __name__=='__main__':unittest.main()
