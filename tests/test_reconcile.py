from datetime import date
from pathlib import Path
import csv
import tempfile
import unittest

from reconcile import InputError, export, reconcile

EX = Path(__file__).resolve().parents[1] / 'examples'
DAY = date(2026, 12, 20)

class ReconcileTests(unittest.TestCase):
    def test_split_shipments_separate_lines_and_unshipped(self):
        r = reconcile(EX/'orders.csv', EX/'shipments.csv', DAY)
        self.assertEqual(r.issues, [])
        rows = {(x[0],x[1]):x for x in r.rows}
        self.assertEqual(rows['A2','1'][4:], (65,35,0,'逾期欠发'))
        self.assertEqual(rows['A2','2'][4:], (10,0,0,'已发齐'))
        self.assertEqual(rows['A3','1'][4:], (0,50,0,'未到期欠发'))
        self.assertEqual(rows['A4','1'][4:], (7,0,2,'超发'))

    def test_block_duplicates_and_unknown_order(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ship.csv'
            p.write_text((EX/'shipments.csv').read_text()+'S002,A2,1,25\nS999,missing,1,3\n',encoding='utf-8')
            r = reconcile(EX/'orders.csv',p,DAY)
            self.assertEqual(r.rows, [])
            self.assertTrue(any('重复' in e for e in r.issues))
            self.assertTrue(any('找不到' in e for e in r.issues))
            with self.assertRaises(InputError):
                export(r,Path(d)/'out.csv')

    def test_due_today_not_overdue_and_export_only_differences(self):
        r = reconcile(EX/'orders.csv',EX/'shipments.csv',date(2026,12,19))
        a = next(x for x in r.rows if x[:2] == ('A2','1'))
        self.assertEqual(a[-1],'未到期欠发')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'out.csv'
            export(r,p)
            with p.open(encoding='utf-8-sig',newline='') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows),3)
            self.assertNotIn('已发齐',[x['状态'] for x in rows])

    def test_xlsx_accepts_date_cells(self):
        from openpyxl import Workbook
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'order.xlsx'
            w=Workbook()
            w.active.append(['订单号','行号','订购数量','承诺发货日'])
            w.active.append(['A2','1',100,date(2026,12,19)])
            w.active.append(['A2','2',10,date(2026,12,19)])
            w.active.append(['A4','1',5,date(2026,12,19)])
            w.save(p)
            r = reconcile(p,EX/'shipments.csv',DAY)
            self.assertFalse(r.issues)
            self.assertEqual(r.rows[0][5],35)

if __name__ == '__main__':
    unittest.main()
