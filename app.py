"""Simple desktop entry point. All processing happens on this computer."""
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from reconcile import COLUMNS, export, reconcile

HERE = Path(__file__).resolve().parent
root = tk.Tk()
root.title('订单对账工具')
root.geometry('980x545')
root.minsize(780, 470)
base = ttk.Frame(root, padding=18)
base.pack(fill='both', expand=True)
ttk.Label(base, text='订单对账工具', font=('TkDefaultFont', 20, 'bold')).pack(anchor='w')
ttk.Label(base, text='选择订单表和发货表，导出欠发或超发清单。文件不会上传。').pack(anchor='w', pady=(3,12))
controls = ttk.Frame(base)
controls.pack(fill='x')
orders = tk.StringVar()
shipments = tk.StringVar()
as_of = tk.StringVar(value=date.today().isoformat())
status = tk.StringVar(value='可先点「加载样例」。')
current = None

def choose(v):
    path = filedialog.askopenfilename(filetypes=[('CSV / Excel', '*.csv *.xlsx')])
    if path:
        v.set(path)

for row, (label, var) in enumerate([('订单表', orders), ('发货表', shipments)]):
    ttk.Label(controls, text=label).grid(row=row, column=0, sticky='w', pady=3)
    ttk.Entry(controls, textvariable=var).grid(row=row, column=1, sticky='ew', padx=9)
    ttk.Button(controls, text='选择文件', command=lambda v=var: choose(v)).grid(row=row, column=2)
controls.columnconfigure(1, weight=1)
actions = ttk.Frame(base)
actions.pack(fill='x', pady=12)
ttk.Label(actions, text='核对日期').pack(side='left')
ttk.Entry(actions, textvariable=as_of, width=12).pack(side='left', padx=7)
results = ttk.Frame(base)
results.pack(fill='both', expand=True)
tree = ttk.Treeview(results, columns=COLUMNS, show='headings')
for column in COLUMNS:
    tree.heading(column, text=column)
    tree.column(column, width=89, anchor='center')
ys = ttk.Scrollbar(results, orient='vertical', command=tree.yview)
tree.configure(yscrollcommand=ys.set)
ys.pack(side='right', fill='y')
tree.pack(side='left', fill='both', expand=True)
ttk.Label(base, textvariable=status, wraplength=740).pack(anchor='w', pady=(10,0))

def invalidate(*_):
    global current
    current = None
    for item in tree.get_children():
        tree.delete(item)
    export_button.state(['disabled'])
    status.set('输入已修改，请重新核对。')

def compare():
    global current
    invalidate()
    try:
        current = reconcile(orders.get(), shipments.get(), date.fromisoformat(as_of.get()))
        if current.issues:
            status.set(f'发现 {len(current.issues)} 条输入错误，未生成对账结果。')
            messagebox.showwarning('先修正输入', '\n'.join(current.issues[:15]) +
                                   ('\n（这里只显示前 15 条；命令行可查看全部。）' if len(current.issues)>15 else ''))
            return
        for row in current.rows:
            tree.insert('', 'end', values=row)
        n = sum(row[-1] != '已发齐' for row in current.rows)
        status.set(f'已核对 {len(current.rows)} 条订单行；差异 {n} 条。导出仅包含差异行。')
        export_button.state(['!disabled'])
    except Exception as e:
        status.set('未生成对账结果。')
        messagebox.showerror('无法核对', str(e))

def sample():
    orders.set(str(HERE/'examples'/'orders.csv'))
    shipments.set(str(HERE/'examples'/'shipments.csv'))
    as_of.set('2026-12-20')
    compare()

def save():
    if current is None or current.issues:
        return
    target = filedialog.asksaveasfilename(defaultextension='.csv', initialfile='订单差异.csv',
                                           filetypes=[('CSV', '*.csv')])
    if not target:
        return
    if Path(target).resolve() in {Path(orders.get()).resolve(), Path(shipments.get()).resolve()}:
        messagebox.showerror('不能覆盖原表', '请另选导出文件。')
        return
    try:
        export(current, target)
        status.set(f'差异清单已导出：{target}')
    except OSError as exc:
        messagebox.showerror('导出失败', str(exc))

ttk.Button(actions, text='加载样例', command=sample).pack(side='right')
export_button = ttk.Button(actions, text='导出差异', command=save)
export_button.pack(side='right', padx=7)
export_button.state(['disabled'])
ttk.Button(actions, text='开始核对', command=compare).pack(side='right')
for var in (orders, shipments, as_of):
    var.trace_add('write', invalidate)
root.mainloop()
