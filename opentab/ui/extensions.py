"""Explicitly loaded trusted plugins; restricted Python macro recording and playback."""
from pathlib import Path

from PyQt6.QtWidgets import QFileDialog, QMessageBox
from ..automation import MAX_BYTES, MAX_STEPS, SheetAPI, parse_script, read_small, replay, script


class PluginContext(SheetAPI):
    """One action receives a private copy of the active worksheet."""
    def __init__(self, win):
        super().__init__(win.ws().clone())
        self._win = win

    def choose_file(self, title='Select input file', filters='All files (*)'):
        return QFileDialog.getOpenFileName(self._win, title, '', filters)[0]


class Extensions:
    def __init__(self, win, bar):
        self.win = win
        self.steps = None
        self.size = 0
        self.plugins = {}
        self.macro_menu = m = bar.addMenu('&Macros')
        self.start_action = win._act(m, 'Start recording worksheet actions…', self.start)
        self.stop_action = win._act(m, 'Stop and save Python macro…', self.stop)
        self.cancel_action = win._act(m, 'Discard recording', self.discard)
        self.play_action = win._act(m, 'Run Python macro…', self.play)
        self.menu = bar.addMenu('&Plugins')
        win._act(self.menu, 'Load trusted Python plugin…', self.load)
        win._act(self.menu, 'Remove loaded plugin menus', self.unload)
        self.menu.addSeparator()
        self.sync()

    def sync(self):
        active = self.steps is not None
        for a in (self.start_action,self.play_action): a.setEnabled(not active)
        for a in (self.stop_action,self.cancel_action): a.setEnabled(active)
        self.macro_menu.setTitle('&Macros ● REC' if active else '&Macros')

    def start(self):
        QMessageBox.information(self.win,'Record worksheet actions',
            'Records cell edits, heading changes, paste, fill down, calculator formulas, and worksheet sort on the current sheet. '
            'Clipboard values and typed data are saved in plain text. Other tools, analyses, undo, files, and plugins are not recorded.')
        self.steps=[]; self.size=0; self.source=self.win.ws(); self.sync()

    def record(self,name,*args):
        if self.steps is None: return
        if self.source is not self.win.ws():
            QMessageBox.warning(self.win,'Recording paused','This action was on a different worksheet and was not recorded.')
            return
        size = len(script([(name,args)]).encode())
        if self.size+size > MAX_BYTES-100 or len(self.steps)>=MAX_STEPS:
            QMessageBox.warning(self.win,'Recording limit','This action was not recorded. Stop and save the recorded steps.')
            return
        self.steps.append((name,args)); self.size+=size

    def discard(self):
        self.steps=None; self.source=None; self.sync()

    def stop(self):
        path,_=QFileDialog.getSaveFileName(self.win,'Save recorded Python macro','worksheet_macro.py','Python (*.py)')
        if not path: return
        try: Path(path).write_text(script(self.steps),encoding='utf-8')
        except OSError as e:
            QMessageBox.warning(self.win,'Could not save macro',str(e)); return
        self.discard(); self.win.notify(f'Saved macro: {path}')

    def commit(self, ws):
        self.win.push_history(); self.win.project.sheets[self.win.sheet]=ws; self.win.sheet_changed()

    def play(self):
        path,_=QFileDialog.getOpenFileName(self.win,'Run recorded macro','','Python macro (*.py)')
        if not path: return
        try:
            steps=parse_script(read_small(path).decode('utf-8-sig'))
            if not steps: return self.win.notify('The macro has no actions.')
            if not self.confirm('Run macro?',f'Apply {len(steps)} worksheet actions to {self.win.ws().name}?'): return
            self.commit(replay(self.win.ws(),steps)); self.win.notify('Macro complete. Use Undo to revert.')
        except Exception as e: QMessageBox.warning(self.win,'Macro not applied',str(e))

    def confirm(self,title,text):
        b=QMessageBox.StandardButton
        return QMessageBox.question(self.win,title,text,b.Yes|b.No,b.No)==b.Yes

    def load(self):
        path,_=QFileDialog.getOpenFileName(self.win,'Load plugin for this session','','Python plugin (*.py)')
        if not path: return
        try:
            path=Path(path).resolve()
            if path in self.plugins: raise ValueError('This plugin is already loaded.')
            source=read_small(path)
            if not self.confirm('Trust this Python plugin?',f'{path}\n\nLoading runs Python with your account permissions, including file and network access. Only load code you have reviewed. Load for this session?'): return
            actions=[]
            def add_action(label, callback):
                if not isinstance(label,str) or not label.strip() or not callable(callback):
                    raise ValueError('Expected add_action(label, callable).')
                actions.append((label,callback))
            env={'__name__':'opentab_user_plugin','__file__':str(path)}
            exec(compile(source,str(path),'exec'),env)
            env['register'](add_action)
            if not actions: raise ValueError('Plugin registered no actions.')
            menu=self.menu.addMenu(path.stem); self.plugins[path]=menu
            for label,cb in actions:
                menu.addAction(label).triggered.connect(lambda checked=False,cb=cb: self.invoke(cb))
        except Exception as e: QMessageBox.warning(self.win,'Plugin load failed',str(e))

    def invoke(self,callback):
        try:
            ctx=PluginContext(self.win)
            if callback(ctx) is not False: self.commit(ctx.ws)
        except Exception as e: QMessageBox.warning(self.win,'Plugin action failed',str(e))

    def unload(self):
        for menu in self.plugins.values():
            self.menu.removeAction(menu.menuAction()); menu.deleteLater()
        self.plugins.clear()
