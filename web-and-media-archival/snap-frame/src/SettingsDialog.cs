using System;
using System.Drawing;
using System.Windows.Forms;

namespace SnapFrame
{
    internal sealed class SettingsDialog : Form
    {
        private readonly Color _bg = Color.FromArgb(30, 31, 34);
        private readonly Color _surface = Color.FromArgb(43, 45, 49);
        private readonly Color _border = Color.FromArgb(56, 58, 64);
        private readonly Color _text = Color.FromArgb(242, 243, 245);
        private readonly Color _muted = Color.FromArgb(181, 186, 193);
        private readonly Color _accent = Color.FromArgb(88, 101, 242);

        private readonly float _dpiScale;
        private readonly TextBox _captureKeyBox;
        private readonly TextBox _undoKeyBox;
        private readonly TrackBar _tintTrack;
        private readonly Label _tintValueLabel;
        private readonly NumericUpDown _ghostHeightUpDown;
        private readonly CheckBox _soundCheck;

        public uint CaptureHotkeyModifiers { get; private set; }
        public Keys CaptureHotkeyKey { get; private set; }
        public uint UndoHotkeyModifiers { get; private set; }
        public Keys UndoHotkeyKey { get; private set; }
        public int TintOpacity { get; private set; }
        public int GhostHeight { get; private set; }
        public bool SoundEnabled { get; private set; }

        public SettingsDialog(AppSettings settings)
        {
            _dpiScale = NativeMethods.GetDpiScaleForPoint(Cursor.Position);

            CaptureHotkeyModifiers = settings.CaptureHotkeyModifiers;
            CaptureHotkeyKey = settings.CaptureHotkeyKey;
            UndoHotkeyModifiers = settings.UndoHotkeyModifiers;
            UndoHotkeyKey = settings.UndoHotkeyKey;
            TintOpacity = settings.TintOpacity;
            GhostHeight = settings.GhostHeight;
            SoundEnabled = settings.SoundEnabled;

            Text = "SnapFrame Settings";
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterParent;
            TopMost = true;
            AutoScaleMode = AutoScaleMode.None;
            ClientSize = new Size(S(410), S(320));
            BackColor = _bg;
            ForeColor = _text;
            Font = new Font("Segoe UI", 9f, FontStyle.Regular);

            int pad = S(18);
            int innerW = ClientSize.Width - pad * 2;
            int btnH = Math.Max(S(26), Font.Height + S(10));
            int y = S(18);

            // Capture Hotkey
            AddLabel("Capture Hotkey (click box & press key):", pad, y);
            y += S(26);
            int capBoxW = S(214);
            _captureKeyBox = CreateHotkeyBox(pad, y + S(2), capBoxW);
            _captureKeyBox.Text = AppSettings.FormatHotkey(CaptureHotkeyModifiers, CaptureHotkeyKey);
            _captureKeyBox.KeyDown += OnCaptureKeyDown;
            Controls.Add(_captureKeyBox);

            int rightX = pad + capBoxW + S(10);
            int rightW = ClientSize.Width - pad - rightX;
            Button resetCapBtn = CreateButton("Default (F9)", rightX, y, rightW, btnH, _surface);
            resetCapBtn.Click += delegate
            {
                CaptureHotkeyModifiers = 0;
                CaptureHotkeyKey = Keys.F9;
                _captureKeyBox.Text = AppSettings.FormatHotkey(CaptureHotkeyModifiers, CaptureHotkeyKey);
            };
            Controls.Add(resetCapBtn);

            y += btnH + S(16);

            // Undo Hotkey
            AddLabel("Undo Hotkey (click box & press key):", pad, y);
            y += S(26);
            _undoKeyBox = CreateHotkeyBox(pad, y + S(2), capBoxW);
            _undoKeyBox.Text = AppSettings.FormatHotkey(UndoHotkeyModifiers, UndoHotkeyKey);
            _undoKeyBox.KeyDown += OnUndoKeyDown;
            Controls.Add(_undoKeyBox);

            int halfW = (rightW - S(6)) / 2;
            Button clearUndoBtn = CreateButton("Clear", rightX, y, halfW, btnH, _surface);
            clearUndoBtn.Click += delegate
            {
                UndoHotkeyModifiers = 0;
                UndoHotkeyKey = Keys.None;
                _undoKeyBox.Text = "None";
            };
            Controls.Add(clearUndoBtn);

            Button resetUndoBtn = CreateButton("Shift+F9", rightX + halfW + S(6), y, rightW - halfW - S(6), btnH, _surface);
            resetUndoBtn.Click += delegate
            {
                UndoHotkeyModifiers = NativeMethods.MOD_SHIFT;
                UndoHotkeyKey = Keys.F9;
                _undoKeyBox.Text = AppSettings.FormatHotkey(UndoHotkeyModifiers, UndoHotkeyKey);
            };
            Controls.Add(resetUndoBtn);

            y += btnH + S(18);

            // Tint Opacity
            AddLabel("Overlay Tint Opacity:", pad, y);
            _tintValueLabel = new Label();
            _tintValueLabel.Text = TintOpacity + "%";
            _tintValueLabel.ForeColor = _text;
            _tintValueLabel.AutoSize = true;
            _tintValueLabel.Location = new Point(ClientSize.Width - pad - S(42), y);
            Controls.Add(_tintValueLabel);
            y += S(24);

            _tintTrack = new TrackBar();
            _tintTrack.Minimum = 0;
            _tintTrack.Maximum = 40;
            _tintTrack.TickFrequency = 5;
            _tintTrack.Value = Math.Max(0, Math.Min(40, TintOpacity));
            _tintTrack.Location = new Point(pad - S(4), y);
            _tintTrack.Size = new Size(innerW + S(8), S(36));
            _tintTrack.BackColor = _bg;
            _tintTrack.ValueChanged += delegate
            {
                _tintValueLabel.Text = _tintTrack.Value + "%";
            };
            Controls.Add(_tintTrack);

            y += S(46);

            // Ghost strip height
            AddLabel("Ghost Strip Height (px):", pad, y + S(3));
            _ghostHeightUpDown = new NumericUpDown();
            _ghostHeightUpDown.Minimum = 20;
            _ghostHeightUpDown.Maximum = 80;
            _ghostHeightUpDown.Increment = 4;
            _ghostHeightUpDown.Value = Math.Max(20, Math.Min(80, GhostHeight));
            _ghostHeightUpDown.Width = S(90);
            _ghostHeightUpDown.Location = new Point(ClientSize.Width - pad - _ghostHeightUpDown.Width, y);
            _ghostHeightUpDown.BackColor = _surface;
            _ghostHeightUpDown.ForeColor = _text;
            Controls.Add(_ghostHeightUpDown);

            y += S(40);

            // Sound checkbox
            _soundCheck = new CheckBox();
            _soundCheck.Text = "Play subtle shutter click sound on capture";
            _soundCheck.Checked = SoundEnabled;
            _soundCheck.AutoSize = true;
            _soundCheck.ForeColor = _text;
            _soundCheck.Location = new Point(pad, y);
            Controls.Add(_soundCheck);

            y += S(42);

            // Buttons
            int actW = S(92);
            int actH = Math.Max(S(26), Font.Height + S(10));
            Button saveBtn = CreateButton("Save", ClientSize.Width - pad - actW, y, actW, actH, _accent);
            saveBtn.Click += OnSaveClick;
            Controls.Add(saveBtn);

            Button cancelBtn = CreateButton("Cancel", saveBtn.Left - S(8) - actW, y, actW, actH, _surface);
            cancelBtn.DialogResult = DialogResult.Cancel;
            Controls.Add(cancelBtn);

            ClientSize = new Size(ClientSize.Width, saveBtn.Bottom + S(16));

            AcceptButton = saveBtn;
            CancelButton = cancelBtn;
        }

        private int S(int px)
        {
            return (int)Math.Round(px * _dpiScale);
        }

        private void AddLabel(string text, int x, int y)
        {
            Label lbl = new Label();
            lbl.Text = text;
            lbl.ForeColor = _muted;
            lbl.AutoSize = true;
            lbl.Location = new Point(x, y);
            Controls.Add(lbl);
        }

        private TextBox CreateHotkeyBox(int x, int y, int width)
        {
            TextBox tb = new TextBox();
            tb.Location = new Point(x, y);
            tb.Width = width;
            tb.ReadOnly = true;
            tb.BackColor = _surface;
            tb.ForeColor = _text;
            tb.BorderStyle = BorderStyle.FixedSingle;
            tb.TextAlign = HorizontalAlignment.Center;
            tb.Cursor = Cursors.Hand;
            return tb;
        }

        private Button CreateButton(string text, int x, int y, int w, int h, Color bgColor)
        {
            Button btn = new Button();
            btn.Text = text;
            btn.Location = new Point(x, y);
            btn.Size = new Size(w, h);
            btn.Padding = new Padding(0);
            btn.TextAlign = ContentAlignment.MiddleCenter;
            btn.UseCompatibleTextRendering = false;
            btn.FlatStyle = FlatStyle.Flat;
            btn.FlatAppearance.BorderColor = bgColor == _accent ? _accent : _border;
            btn.FlatAppearance.BorderSize = 1;
            btn.BackColor = bgColor;
            btn.ForeColor = _text;
            btn.Cursor = Cursors.Hand;
            return btn;
        }

        private static bool IsModifierOnly(Keys keyCode)
        {
            return keyCode == Keys.ControlKey
                || keyCode == Keys.ShiftKey
                || keyCode == Keys.Menu
                || keyCode == Keys.LWin
                || keyCode == Keys.RWin
                || keyCode == Keys.None;
        }

        private static uint ExtractModifiers(KeyEventArgs e)
        {
            uint mods = 0;
            if (e.Control) mods |= NativeMethods.MOD_CONTROL;
            if (e.Alt) mods |= NativeMethods.MOD_ALT;
            if (e.Shift) mods |= NativeMethods.MOD_SHIFT;
            return mods;
        }

        private void OnCaptureKeyDown(object sender, KeyEventArgs e)
        {
            e.SuppressKeyPress = true;
            e.Handled = true;
            if (IsModifierOnly(e.KeyCode))
            {
                return;
            }
            if (e.KeyCode == Keys.Escape)
            {
                return;
            }
            CaptureHotkeyModifiers = ExtractModifiers(e);
            CaptureHotkeyKey = e.KeyCode;
            _captureKeyBox.Text = AppSettings.FormatHotkey(CaptureHotkeyModifiers, CaptureHotkeyKey);
        }

        private void OnUndoKeyDown(object sender, KeyEventArgs e)
        {
            e.SuppressKeyPress = true;
            e.Handled = true;
            if (IsModifierOnly(e.KeyCode))
            {
                return;
            }
            if (e.KeyCode == Keys.Escape)
            {
                return;
            }
            UndoHotkeyModifiers = ExtractModifiers(e);
            UndoHotkeyKey = e.KeyCode;
            _undoKeyBox.Text = AppSettings.FormatHotkey(UndoHotkeyModifiers, UndoHotkeyKey);
        }

        private void OnSaveClick(object sender, EventArgs e)
        {
            if (CaptureHotkeyKey == Keys.None)
            {
                MessageBox.Show(this, "Please assign a Capture hotkey.", "SnapFrame",
                    MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }

            if (UndoHotkeyKey != Keys.None
                && UndoHotkeyKey == CaptureHotkeyKey
                && UndoHotkeyModifiers == CaptureHotkeyModifiers)
            {
                MessageBox.Show(this, "Capture and Undo hotkeys must be different.", "SnapFrame",
                    MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }

            TintOpacity = _tintTrack.Value;
            GhostHeight = (int)_ghostHeightUpDown.Value;
            SoundEnabled = _soundCheck.Checked;
            DialogResult = DialogResult.OK;
            Close();
        }
    }
}
