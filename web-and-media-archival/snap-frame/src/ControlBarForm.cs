using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Windows.Forms;

namespace SnapFrame
{
    internal sealed class ControlBarForm : Form
    {
        private const int HotkeyCaptureId = 1;
        private const int HotkeyUndoId = 2;
        private const int HotkeyArrowLeftId = 3;
        private const int HotkeyArrowUpId = 4;
        private const int HotkeyArrowRightId = 5;
        private const int HotkeyArrowDownId = 6;

        private float _dpiScale = 1.0f;
        private int _barHeight = 118;
        private int _barMinWidth = 600;
        private int _barGap = 4;
        private int _sep1Y = 44;
        private int _sep2Y = 82;
        private int _row1Y = 6;
        private int _row1H = 34;
        private int _row2Y = 50;
        private int _row2H = 32;
        private int _row3Y = 92;
        private int _row3H = 32;

        private readonly Color _bg = Color.FromArgb(30, 31, 34);
        private readonly Color _surface = Color.FromArgb(43, 45, 49);
        private readonly Color _surfaceHover = Color.FromArgb(56, 58, 64);
        private readonly Color _border = Color.FromArgb(56, 58, 64);
        private readonly Color _text = Color.FromArgb(242, 243, 245);
        private readonly Color _muted = Color.FromArgb(181, 186, 193);
        private readonly Color _accent = Color.FromArgb(88, 101, 242);
        private readonly Color _success = Color.FromArgb(35, 165, 90);
        private readonly Color _warning = Color.FromArgb(240, 178, 50);
        private readonly Color _danger = Color.FromArgb(218, 55, 60);

        private readonly int[] _tintPresets = new int[] { 0, 8, 14, 22 };

        private readonly AppSettings _settings;
        private readonly UndoHistory _undoHistory;
        private readonly TintOverlayForm _tintForm;
        private readonly GhostStripForm _ghostForm;
        private readonly BorderFrameForm _borderForm;
        private readonly ToolTip _toolTip;
        private readonly System.Windows.Forms.Timer _statusTimer;
        private readonly System.Windows.Forms.Timer _arrowMoveTimer;
        private readonly System.Windows.Forms.Timer _heightRepeatTimer;

        // Row 1 controls
        private Label _gripLabel;
        private Button _sizePresetBtn;
        private Button _heightDecBtn;
        private Button _heightIncBtn;
        private ContextMenuStrip _sizePresetMenu;
        private Button _captureBtn;
        private Button _undoBtn;
        private Button _settingsBtn;
        private Button _minBtn;
        private Button _closeBtn;

        // Row 2 controls (Folder & Overlay toggles)
        private Button _folderBtn;
        private Button _openBtn;
        private Button _arrowMoveBtn;
        private CheckBox _ghostCheck;
        private Button _tintBtn;

        // Row 3 controls (Date prefix & Next filename preview)
        private Label _dateLabel;
        private Button _datePrevBtn;
        private Panel _dateBoxHost;
        private TextBox _dateBox;
        private Button _dateNextBtn;
        private Button _dateFmtBtn;
        private Label _nextLabel;

        private bool _isCapturing;
        private bool _isDraggingBar;
        private Point _dragStartScreen;
        private Rectangle _dragStartCaptureRect;
        private bool _isMinimized;
        private bool _arrowMoveEnabled;
        private bool _arrowHotkeysRegistered;
        private int _arrowHoldStartTick;
        private int _heightRepeatBaseDelta;
        private int _heightRepeatStartTick;
        private string _persistentWarning;

        public ControlBarForm()
        {
            _settings = AppSettings.Load();
            _undoHistory = new UndoHistory();
            _toolTip = new ToolTip();
            _statusTimer = new System.Windows.Forms.Timer();
            _statusTimer.Tick += OnStatusTimerTick;
            _arrowMoveTimer = new System.Windows.Forms.Timer();
            _arrowMoveTimer.Interval = 20;
            _arrowMoveTimer.Tick += OnArrowMoveTimerTick;
            _heightRepeatTimer = new System.Windows.Forms.Timer();
            _heightRepeatTimer.Interval = 35;
            _heightRepeatTimer.Tick += OnHeightRepeatTimerTick;

            Text = "SnapFrame";
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = true;
            TopMost = true;
            AutoScaleMode = AutoScaleMode.None;
            StartPosition = FormStartPosition.Manual;
            KeyPreview = true;
            BackColor = _bg;
            ForeColor = _text;
            Font = new Font("Segoe UI", 9f, FontStyle.Regular);
            DoubleBuffered = true;

            _tintForm = new TintOverlayForm();
            _tintForm.SetTintOpacity(_settings.TintOpacity);
            _ghostForm = new GhostStripForm();
            _borderForm = new BorderFrameForm();
            _borderForm.CaptureRectChanged += OnBorderCaptureRectChanged;

            Rectangle initialRect = AppSettings.ClampRectToVirtualScreen(_settings.GetCaptureRect());
            _settings.SetCaptureRect(initialRect);
            _dpiScale = NativeMethods.GetDpiScaleForPoint(initialRect.Location);

            _arrowMoveEnabled = _settings.ArrowMoveEnabled;

            BuildUi();
            UpdateArrowMoveButtonVisual();
            UpdateDateFormatButtonVisual();

            _borderForm.SetCaptureRect(initialRect);
            SyncChildOverlays(initialRect);
            ApplyDpiLayout();
            PositionBarRelativeToBorder();
            RefreshNextFileLabel();
            UpdateUndoButtonState();
            UpdateTintButtonText();
            UpdateFolderButtonText();

            MouseDown += OnBarMouseDown;
            MouseMove += OnBarMouseMove;
            MouseUp += OnBarMouseUp;
        }

        private int S(int px)
        {
            return (int)Math.Round(px * _dpiScale);
        }

        private int GetFontPixelHeight(Font font)
        {
            Size sz = TextRenderer.MeasureText("Ag", font, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.SingleLine);
            return Math.Max(font.Height, sz.Height);
        }

        private int MeasureWidth(string text, Font font, int padPx, int minPx)
        {
            Size sz = TextRenderer.MeasureText(text ?? "", font, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.SingleLine);
            int w = sz.Width + S(padPx);
            int minW = S(minPx);
            return w < minW ? minW : w;
        }

        private void BuildUi()
        {
            // Row 1 controls (Title, Size, Capture, Undo, Settings, Min, Close)
            _gripLabel = new Label();
            _gripLabel.Text = ":: SnapFrame";
            _gripLabel.Font = new Font("Segoe UI", 9.5f, FontStyle.Bold);
            _gripLabel.ForeColor = _text;
            _gripLabel.AutoSize = true;
            _gripLabel.Cursor = Cursors.SizeAll;
            _gripLabel.MouseDown += OnBarMouseDown;
            _gripLabel.MouseMove += OnBarMouseMove;
            _gripLabel.MouseUp += OnBarMouseUp;
            _toolTip.SetToolTip(_gripLabel, "Drag to move capture frame");
            Controls.Add(_gripLabel);

            _sizePresetBtn = CreateFlatButton("750 x 1050 \u25BE", 0, 0, 114, 24, _surface, _text);
            _sizePresetBtn.Font = new Font("Consolas", 8.5f, FontStyle.Regular);
            _sizePresetBtn.Click += delegate
            {
                _sizePresetMenu.Show(_sizePresetBtn, new Point(0, _sizePresetBtn.Height));
            };
            _toolTip.SetToolTip(_sizePresetBtn, "Choose a capture size preset");
            Controls.Add(_sizePresetBtn);

            _heightDecBtn = CreateFlatButton("-10", 0, 0, 34, 24, _surface, _text);
            _heightDecBtn.Font = new Font("Segoe UI", 8.25f, FontStyle.Regular);
            _heightDecBtn.MouseDown += delegate (object sender, MouseEventArgs e)
            {
                if (e.Button == MouseButtons.Left)
                {
                    StartHeightRepeat(-1);
                }
            };
            _heightDecBtn.MouseUp += delegate { StopHeightRepeat(); };
            _heightDecBtn.MouseCaptureChanged += delegate { StopHeightRepeat(); };
            _toolTip.SetToolTip(_heightDecBtn, "Decrease capture height by 10 px (hold for fast, Shift: 50 px)");
            Controls.Add(_heightDecBtn);

            _heightIncBtn = CreateFlatButton("+10", 0, 0, 34, 24, _surface, _text);
            _heightIncBtn.Font = new Font("Segoe UI", 8.25f, FontStyle.Regular);
            _heightIncBtn.MouseDown += delegate (object sender, MouseEventArgs e)
            {
                if (e.Button == MouseButtons.Left)
                {
                    StartHeightRepeat(1);
                }
            };
            _heightIncBtn.MouseUp += delegate { StopHeightRepeat(); };
            _heightIncBtn.MouseCaptureChanged += delegate { StopHeightRepeat(); };
            _toolTip.SetToolTip(_heightIncBtn, "Increase capture height by 10 px (hold for fast, Shift: 50 px)");
            Controls.Add(_heightIncBtn);

            BuildSizePresetMenu();

            _captureBtn = CreateFlatButton("", 0, 0, 128, 34, _accent, _text);
            _captureBtn.Font = new Font("Segoe UI", 8.75f, FontStyle.Bold);
            _captureBtn.FlatAppearance.BorderSize = 0;
            _captureBtn.FlatAppearance.MouseOverBackColor = Color.FromArgb(71, 82, 196);
            _captureBtn.Click += delegate { PerformCapture(); };
            UpdateCaptureButtonText();
            Controls.Add(_captureBtn);

            _undoBtn = CreateFlatButton("Undo", 0, 0, 68, 34, _surface, _text);
            _undoBtn.Click += delegate { PerformUndo(); };
            UpdateUndoTooltip();
            Controls.Add(_undoBtn);

            _settingsBtn = CreateFlatButton("Settings", 0, 0, 82, 34, _surface, _text);
            _settingsBtn.Click += delegate { OpenSettingsDialog(); };
            _toolTip.SetToolTip(_settingsBtn, "Configure hotkeys, tint opacity, ghost strip, and sound");
            Controls.Add(_settingsBtn);

            _minBtn = CreateFlatButton("_", 0, 0, 36, 34, _surface, _text);
            _minBtn.Click += delegate { MinimizeAll(); };
            _toolTip.SetToolTip(_minBtn, "Minimize SnapFrame and hide overlay");
            Controls.Add(_minBtn);

            _closeBtn = CreateFlatButton("X", 0, 0, 36, 34, _surface, _text);
            _closeBtn.FlatAppearance.MouseOverBackColor = _danger;
            _closeBtn.Click += delegate { Close(); };
            _toolTip.SetToolTip(_closeBtn, "Close SnapFrame");
            Controls.Add(_closeBtn);

            // Row 2 controls (Folder, Open, Ghost, Tint)
            _folderBtn = CreateFlatButton("Folder", 0, 0, 170, 32, _surface, _text);
            _folderBtn.TextAlign = ContentAlignment.MiddleLeft;
            _folderBtn.AutoEllipsis = true;
            _folderBtn.Click += delegate { ChooseFolder(); };
            Controls.Add(_folderBtn);

            _openBtn = CreateFlatButton("Open", 0, 0, 60, 32, _surface, _muted);
            _openBtn.Click += delegate { OpenSaveFolder(); };
            _toolTip.SetToolTip(_openBtn, "Open save folder in Explorer");
            Controls.Add(_openBtn);

            _arrowMoveBtn = CreateFlatButton("Arrows", 0, 0, 78, 32, _surface, _text);
            _arrowMoveBtn.Font = new Font("Segoe UI", 8.25f, FontStyle.Regular);
            _arrowMoveBtn.Click += delegate { SetArrowMoveEnabled(!_arrowMoveEnabled); };
            _toolTip.SetToolTip(_arrowMoveBtn, "Toggle sticky arrow-key pixel alignment (tap = 1 px, hold = accelerate)");
            Controls.Add(_arrowMoveBtn);

            _ghostCheck = new CheckBox();
            _ghostCheck.Text = "Ghost";
            _ghostCheck.Checked = _settings.GhostEnabled;
            _ghostCheck.AutoSize = true;
            _ghostCheck.ForeColor = _text;
            _ghostCheck.Font = new Font("Segoe UI", 8.5f, FontStyle.Regular);
            _ghostCheck.CheckedChanged += OnGhostCheckChanged;
            _toolTip.SetToolTip(_ghostCheck, "Show faint strip from bottom of previous screenshot for scroll alignment");
            Controls.Add(_ghostCheck);

            _tintBtn = CreateFlatButton("Tint 12%", 0, 0, 82, 32, _surface, _text);
            _tintBtn.Font = new Font("Segoe UI", 8.25f, FontStyle.Regular);
            _tintBtn.Click += delegate { CycleTintOpacity(); };
            _toolTip.SetToolTip(_tintBtn, "Cycle translucent tint opacity");
            Controls.Add(_tintBtn);

            // Row 3 controls (Date prefix & Next filename preview)
            _dateLabel = new Label();
            _dateLabel.Text = "Date:";
            _dateLabel.ForeColor = _muted;
            _dateLabel.Font = new Font("Segoe UI", 8.5f, FontStyle.Regular);
            _dateLabel.AutoSize = true;
            Controls.Add(_dateLabel);

            _datePrevBtn = CreateFlatButton("<", 0, 0, 30, 32, _surface, _text);
            _datePrevBtn.Click += delegate { StepDate(-1); };
            _toolTip.SetToolTip(_datePrevBtn, "Previous day (-1 day)");
            Controls.Add(_datePrevBtn);

            _dateBoxHost = new Panel();
            _dateBoxHost.BackColor = _surface;
            _dateBoxHost.Cursor = Cursors.IBeam;
            _dateBoxHost.Paint += OnDateBoxHostPaint;
            _dateBoxHost.Click += delegate { _dateBox.Focus(); };
            Controls.Add(_dateBoxHost);

            _dateBox = new TextBox();
            _dateBox.Text = DateTime.Today.ToString(_settings.GetDateFormatString());
            _dateBox.BackColor = _surface;
            _dateBox.ForeColor = _text;
            _dateBox.BorderStyle = BorderStyle.None;
            _dateBox.Font = new Font("Consolas", 9.5f, FontStyle.Regular);
            _dateBox.TextAlign = HorizontalAlignment.Center;
            _dateBox.TextChanged += delegate { RefreshNextFileLabel(); };
            _dateBox.KeyDown += OnDateBoxKeyDown;
            _dateBox.Enter += delegate
            {
                SuspendArrowHotkeys();
            };
            _dateBox.Leave += delegate
            {
                ResumeArrowHotkeys();
            };
            _toolTip.SetToolTip(_dateBox, "Date prefix for filenames (YYYY-MM-DD / YYYY.MM.DD or custom text)");
            _dateBoxHost.Controls.Add(_dateBox);

            _dateNextBtn = CreateFlatButton(">", 0, 0, 30, 32, _surface, _text);
            _dateNextBtn.Click += delegate { StepDate(1); };
            _toolTip.SetToolTip(_dateNextBtn, "Next day (+1 day)");
            Controls.Add(_dateNextBtn);

            _dateFmtBtn = CreateFlatButton("YYYY-MM-DD", 0, 0, 82, 32, _surface, _text);
            _dateFmtBtn.Font = new Font("Consolas", 8f, FontStyle.Regular);
            _dateFmtBtn.Click += delegate { ToggleDateFormat(); };
            _toolTip.SetToolTip(_dateFmtBtn, "Toggle date delimiter between YYYY-MM-DD and YYYY.MM.DD");
            Controls.Add(_dateFmtBtn);

            _nextLabel = new Label();
            _nextLabel.ForeColor = _muted;
            _nextLabel.Font = new Font("Segoe UI", 8.5f, FontStyle.Regular);
            _nextLabel.AutoEllipsis = true;
            _nextLabel.TextAlign = ContentAlignment.MiddleLeft;
            Controls.Add(_nextLabel);
        }

        private void BuildSizePresetMenu()
        {
            _sizePresetMenu = new ContextMenuStrip();
            _sizePresetMenu.ShowImageMargin = false;
            _sizePresetMenu.BackColor = _bg;
            _sizePresetMenu.ForeColor = _text;
            _sizePresetMenu.Font = new Font("Segoe UI", 9f, FontStyle.Regular);
            _sizePresetMenu.Renderer = new ToolStripProfessionalRenderer(new DarkMenuColorTable(_bg, _surfaceHover, _border));

            AddSizePresetItem("750 x 1000  (Chat Compact)", 750, 1000);
            AddSizePresetItem("750 x 1050  (Chat Standard)", 750, 1050);
            AddSizePresetItem("750 x 1100  (Chat Medium)", 750, 1100);
            AddSizePresetItem("750 x 1200  (Chat Tall)", 750, 1200);
            _sizePresetMenu.Items.Add(new ToolStripSeparator());
            AddSizePresetItem("850 x 1100  (Telegram / WhatsApp Wide)", 850, 1100);
            AddSizePresetItem("900 x 1100  (Discord Embeds)", 900, 1100);
            AddSizePresetItem("1050 x 1200  (Wide / Media)", 1050, 1200);
            _sizePresetMenu.Items.Add(new ToolStripSeparator());
            AddWidthPresetItem("Set Width to 750 (keep height)", 750);
            AddWidthPresetItem("Set Width to 900 (keep height)", 900);
        }

        private void AddSizePresetItem(string label, int width, int height)
        {
            ToolStripMenuItem item = new ToolStripMenuItem(label);
            item.ForeColor = _text;
            item.BackColor = _bg;
            item.Click += delegate { ApplyCaptureSize(width, height); };
            _sizePresetMenu.Items.Add(item);
        }

        private void AddWidthPresetItem(string label, int width)
        {
            ToolStripMenuItem item = new ToolStripMenuItem(label);
            item.ForeColor = _text;
            item.BackColor = _bg;
            item.Click += delegate
            {
                Rectangle cur = _borderForm.CaptureRect;
                ApplyCaptureSize(width, cur.Height);
            };
            _sizePresetMenu.Items.Add(item);
        }

        private void ApplyCaptureSize(int width, int height)
        {
            ApplyCaptureSize(width, height, true);
        }

        private void ApplyCaptureSize(int width, int height, bool saveSettings)
        {
            Rectangle cur = _borderForm.CaptureRect;
            Screen screen = Screen.FromRectangle(cur);
            Rectangle bounds = screen.Bounds;

            int maxW = Math.Max(AppSettings.MinCaptureWidth, bounds.Width);
            int maxH = Math.Max(AppSettings.MinCaptureHeight, bounds.Height - S(20));

            int newW = Math.Max(AppSettings.MinCaptureWidth, Math.Min(width, maxW));
            int newH = Math.Max(AppSettings.MinCaptureHeight, Math.Min(height, maxH));

            int newX = cur.X;
            int newY = cur.Y;
            if (newX + newW > bounds.Right)
            {
                newX = Math.Max(bounds.Left, bounds.Right - newW);
            }
            if (newY + newH > bounds.Bottom)
            {
                newY = Math.Max(bounds.Top, bounds.Bottom - newH);
            }

            Rectangle next = new Rectangle(newX, newY, newW, newH);
            _borderForm.SetCaptureRect(next);
            _settings.SetCaptureRect(next);
            if (saveSettings)
            {
                _settings.Save();
            }
            SyncChildOverlays(next);
            PositionBarRelativeToBorder();
        }

        private void AdjustCaptureHeight(int delta)
        {
            AdjustCaptureHeight(delta, true);
        }

        private void AdjustCaptureHeight(int delta, bool saveSettings)
        {
            Rectangle cur = _borderForm.CaptureRect;
            ApplyCaptureSize(cur.Width, cur.Height + delta, saveSettings);
        }

        internal static int ComputeHeightRepeatStep(int elapsedMs, int baseDelta)
        {
            if (elapsedMs < 280)
            {
                return 0;
            }
            if (elapsedMs < 850)
            {
                return baseDelta;
            }
            return baseDelta * 2;
        }

        private void StartHeightRepeat(int sign)
        {
            _heightRepeatBaseDelta = sign * ((ModifierKeys & Keys.Shift) != 0 ? 50 : 10);
            AdjustCaptureHeight(_heightRepeatBaseDelta, false);
            _heightRepeatStartTick = Environment.TickCount;
            _heightRepeatTimer.Start();
        }

        private void StopHeightRepeat()
        {
            if (_heightRepeatTimer.Enabled)
            {
                _heightRepeatTimer.Stop();
                _settings.Save();
            }
        }

        private void OnHeightRepeatTimerTick(object sender, EventArgs e)
        {
            if (!NativeMethods.IsKeyDown(NativeMethods.VK_LBUTTON))
            {
                StopHeightRepeat();
                return;
            }

            int elapsed = unchecked(Environment.TickCount - _heightRepeatStartTick);
            int step = ComputeHeightRepeatStep(elapsed, _heightRepeatBaseDelta);
            if (step != 0)
            {
                AdjustCaptureHeight(step, false);
            }
        }

        private void OnDateBoxHostPaint(object sender, PaintEventArgs e)
        {
            using (Pen p = new Pen(_border, 1))
            {
                e.Graphics.DrawRectangle(p, 0, 0, _dateBoxHost.Width - 1, _dateBoxHost.Height - 1);
            }
        }

        private Button CreateFlatButton(string text, int x, int y, int w, int h, Color bgColor, Color fgColor)
        {
            Button btn = new Button();
            btn.Text = text;
            btn.Location = new Point(x, y);
            btn.Size = new Size(w, h);
            btn.Padding = new Padding(0);
            btn.Margin = new Padding(0);
            btn.TextAlign = ContentAlignment.MiddleCenter;
            btn.UseCompatibleTextRendering = false;
            btn.FlatStyle = FlatStyle.Flat;
            btn.FlatAppearance.BorderColor = _border;
            btn.FlatAppearance.BorderSize = 1;
            btn.FlatAppearance.MouseOverBackColor = _surfaceHover;
            btn.BackColor = bgColor;
            btn.ForeColor = fgColor;
            btn.Cursor = Cursors.Hand;
            btn.TabStop = false;
            return btn;
        }

        private void ApplyDpiLayout()
        {
            _barGap = S(4);
            int padX = S(6);
            int gap = S(4);

            // Row 1: Primary controls
            int row1FontH = Math.Max(GetFontPixelHeight(_captureBtn.Font), GetFontPixelHeight(_settingsBtn.Font));
            _row1Y = S(4);
            _row1H = Math.Max(S(24), row1FontH + S(8));

            _gripLabel.Location = new Point(S(8), _row1Y + (_row1H - _gripLabel.Height) / 2);

            _sizePresetBtn.Size = new Size(MeasureWidth("1920 x 1200 \u25BE", _sizePresetBtn.Font, 16, 108), _row1H);
            _sizePresetBtn.Location = new Point(_gripLabel.Right + S(8), _row1Y);

            int stepBtnW = Math.Max(
                MeasureWidth("-10", _heightDecBtn.Font, 18, 42),
                MeasureWidth("+10", _heightIncBtn.Font, 18, 42));
            _heightDecBtn.Size = new Size(stepBtnW, _row1H);
            _heightDecBtn.Location = new Point(_sizePresetBtn.Right + S(3), _row1Y);
            _heightIncBtn.Size = new Size(stepBtnW, _row1H);
            _heightIncBtn.Location = new Point(_heightDecBtn.Right + S(2), _row1Y);

            if (_sizePresetMenu != null)
            {
                _sizePresetMenu.Font = new Font("Segoe UI", 9f, FontStyle.Regular);
            }

            _captureBtn.Size = new Size(MeasureWidth(_captureBtn.Text, _captureBtn.Font, 14, 96), _row1H);
            _undoBtn.Size = new Size(MeasureWidth(_undoBtn.Text, _undoBtn.Font, 14, 48), _row1H);
            _settingsBtn.Size = new Size(MeasureWidth(_settingsBtn.Text, _settingsBtn.Font, 14, 60), _row1H);
            _minBtn.Size = new Size(S(28), _row1H);
            _closeBtn.Size = new Size(S(28), _row1H);

            _sep1Y = _row1Y + _row1H + S(4);

            // Row 2: Folder & overlay toggles
            _row2Y = _sep1Y + S(4);
            _row2H = Math.Max(S(23), GetFontPixelHeight(_folderBtn.Font) + S(8));

            _folderBtn.Padding = new Padding(S(6), 0, S(4), 0);
            _openBtn.Size = new Size(MeasureWidth(_openBtn.Text, _openBtn.Font, 12, 44), _row2H);
            _arrowMoveBtn.Size = new Size(MeasureWidth("Arrows: ON", _arrowMoveBtn.Font, 16, 74), _row2H);
            _tintBtn.Size = new Size(MeasureWidth("Tint 40%", _tintBtn.Font, 14, 62), _row2H);

            _sep2Y = _row2Y + _row2H + S(4);

            // Row 3: Dedicated Date Prefix & Filename Preview
            _row3Y = _sep2Y + S(4);
            _row3H = Math.Max(S(23), Math.Max(GetFontPixelHeight(_dateBox.Font) + S(8), _dateBox.PreferredHeight + S(6)));

            _dateLabel.Location = new Point(padX, _row3Y + (_row3H - _dateLabel.Height) / 2);
            _datePrevBtn.Size = new Size(S(24), _row3H);
            _dateNextBtn.Size = new Size(S(24), _row3H);

            int dateHostW = Math.Max(S(170), MeasureWidth("2026-12-22 - 000", _dateBox.Font, 18, 170));
            _dateBoxHost.Size = new Size(dateHostW, _row3H);

            int dx = _dateLabel.Right + S(6);
            _datePrevBtn.Location = new Point(dx, _row3Y);
            dx = _datePrevBtn.Right + S(3);
            _dateBoxHost.Location = new Point(dx, _row3Y);
            int boxPadX = S(6);
            int boxH = Math.Max(_dateBox.PreferredHeight, GetFontPixelHeight(_dateBox.Font));
            _dateBox.SetBounds(boxPadX, Math.Max(1, (_dateBoxHost.Height - boxH) / 2),
                Math.Max(40, _dateBoxHost.Width - boxPadX * 2), boxH);
            dx = _dateBoxHost.Right + S(3);
            _dateNextBtn.Location = new Point(dx, _row3Y);

            _dateFmtBtn.Size = new Size(MeasureWidth("YYYY.MM.DD", _dateFmtBtn.Font, 14, 78), _row3H);
            _dateFmtBtn.Location = new Point(_dateNextBtn.Right + S(5), _row3Y);

            int row1ButtonsW = _captureBtn.Width + gap + _undoBtn.Width + gap + _settingsBtn.Width + S(6) + _minBtn.Width + gap + _closeBtn.Width;
            int row1Needed = _heightIncBtn.Right + S(12) + row1ButtonsW + padX;
            int row2Needed = padX + S(130) + gap + _openBtn.Width + S(8) + _arrowMoveBtn.Width + S(8) + _ghostCheck.Width + S(8) + _tintBtn.Width + padX;
            int row3Needed = _dateFmtBtn.Right + S(8) + S(160) + padX;

            _barMinWidth = Math.Max(row1Needed, Math.Max(row2Needed, row3Needed));
            _barHeight = _row3Y + _row3H + S(5);

            LayoutBarControls();
        }

        private void LayoutBarControls()
        {
            int w = ClientSize.Width;
            int padX = S(6);
            int gap = S(4);

            // Row 1: Right-aligned action buttons
            int rx = w - padX;
            _closeBtn.Location = new Point(rx - _closeBtn.Width, _row1Y);
            rx -= _closeBtn.Width + gap;
            _minBtn.Location = new Point(rx - _minBtn.Width, _row1Y);
            rx -= _minBtn.Width + S(6);
            _settingsBtn.Location = new Point(rx - _settingsBtn.Width, _row1Y);
            rx -= _settingsBtn.Width + gap;
            _undoBtn.Location = new Point(rx - _undoBtn.Width, _row1Y);
            rx -= _undoBtn.Width + gap;
            _captureBtn.Location = new Point(rx - _captureBtn.Width, _row1Y);

            // Row 2: Right-aligned toggles, stretching Folder button
            int r2 = w - padX;
            _tintBtn.Location = new Point(r2 - _tintBtn.Width, _row2Y);
            r2 -= _tintBtn.Width + S(8);
            _ghostCheck.Location = new Point(r2 - _ghostCheck.Width, _row2Y + (_row2H - _ghostCheck.Height) / 2);
            r2 -= _ghostCheck.Width + S(8);
            _arrowMoveBtn.Location = new Point(r2 - _arrowMoveBtn.Width, _row2Y);
            r2 -= _arrowMoveBtn.Width + S(8);

            _openBtn.Location = new Point(r2 - _openBtn.Width, _row2Y);
            int folderW = Math.Max(S(130), _openBtn.Left - gap - padX);
            _folderBtn.Location = new Point(padX, _row2Y);
            _folderBtn.Size = new Size(folderW, _row2H);

            // Row 3: Next-filename preview takes remaining width
            int nextLeft = _dateFmtBtn.Right + S(8);
            int nextWidth = Math.Max(S(100), w - padX - nextLeft);
            _nextLabel.Location = new Point(nextLeft, _row3Y);
            _nextLabel.Size = new Size(nextWidth, _row3H);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            using (Pen borderPen = new Pen(_border, 1))
            {
                e.Graphics.DrawRectangle(borderPen, 0, 0, Width - 1, Height - 1);
            }
            using (Pen sepPen = new Pen(Color.FromArgb(43, 45, 49), 1))
            {
                e.Graphics.DrawLine(sepPen, S(6), _sep1Y, Width - S(7), _sep1Y);
                e.Graphics.DrawLine(sepPen, S(6), _sep2Y, Width - S(7), _sep2Y);
            }
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.Style |= NativeMethods.WS_MINIMIZEBOX;
                return cp;
            }
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            float winScale = NativeMethods.GetDpiScaleForWindow(Handle);
            if (Math.Abs(winScale - _dpiScale) > 0.01f)
            {
                _dpiScale = winScale;
                ApplyDpiLayout();
                PositionBarRelativeToBorder();
            }
            RegisterGlobalHotkeys();
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            float winScale = NativeMethods.GetDpiScaleForWindow(Handle);
            if (winScale > 0f)
            {
                _dpiScale = winScale;
            }
            ApplyDpiLayout();
            PositionBarRelativeToBorder();
            ShowOverlays();
        }

        protected override void OnResize(EventArgs e)
        {
            base.OnResize(e);
            if (WindowState == FormWindowState.Minimized)
            {
                SuspendArrowHotkeys();
                _isMinimized = true;
                HideOverlays();
            }
            else if (_isMinimized && WindowState == FormWindowState.Normal)
            {
                _isMinimized = false;
                PositionBarRelativeToBorder();
                ShowOverlays();
                ResumeArrowHotkeys();
            }
        }

        protected override void OnDeactivate(EventArgs e)
        {
            base.OnDeactivate(e);
            if (_dateBox != null && _dateBox.Focused)
            {
                ActiveControl = null;
                ResumeArrowHotkeys();
            }
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            SuspendArrowHotkeys();
            UnregisterGlobalHotkeys();
            _settings.ArrowMoveEnabled = _arrowMoveEnabled;
            _settings.SetCaptureRect(_borderForm.CaptureRect);
            _settings.Save();
            _statusTimer.Stop();
            _statusTimer.Dispose();
            _arrowMoveTimer.Stop();
            _arrowMoveTimer.Dispose();
            _heightRepeatTimer.Stop();
            _heightRepeatTimer.Dispose();
            _tintForm.Dispose();
            _ghostForm.Dispose();
            _borderForm.Dispose();
            _undoHistory.Dispose();
            if (_sizePresetMenu != null)
            {
                _sizePresetMenu.Dispose();
            }
            _toolTip.Dispose();
            base.OnFormClosing(e);
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == NativeMethods.WM_SYSCOMMAND && (m.WParam.ToInt32() & 0xFFF0) == NativeMethods.SC_MINIMIZE)
            {
                SuspendArrowHotkeys();
                _isMinimized = true;
                HideOverlays();
            }
            if (m.Msg == NativeMethods.WM_HOTKEY)
            {
                int id = m.WParam.ToInt32();
                if (id == HotkeyCaptureId)
                {
                    PerformCapture();
                    return;
                }
                if (id == HotkeyUndoId)
                {
                    PerformUndo();
                    return;
                }
                if (_arrowMoveEnabled)
                {
                    int step = (ModifierKeys & Keys.Shift) != 0 ? 10 : 1;
                    if (id == HotkeyArrowLeftId)
                    {
                        StartArrowMove(-step, 0);
                        return;
                    }
                    if (id == HotkeyArrowRightId)
                    {
                        StartArrowMove(step, 0);
                        return;
                    }
                    if (id == HotkeyArrowUpId)
                    {
                        StartArrowMove(0, -step);
                        return;
                    }
                    if (id == HotkeyArrowDownId)
                    {
                        StartArrowMove(0, step);
                        return;
                    }
                }
            }
            if (m.Msg == NativeMethods.WM_DPICHANGED)
            {
                int newDpi = m.WParam.ToInt32() & 0xFFFF;
                if (newDpi > 0)
                {
                    _dpiScale = newDpi / 96f;
                    ApplyDpiLayout();
                    PositionBarRelativeToBorder();
                }
                return;
            }
            base.WndProc(ref m);
        }

        protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
        {
            if (_dateBox.Focused)
            {
                return base.ProcessCmdKey(ref msg, keyData);
            }

            Keys keyCode = keyData & Keys.KeyCode;
            bool shift = (keyData & Keys.Shift) != 0;
            bool ctrl = (keyData & Keys.Control) != 0;

            if (keyCode == Keys.Enter && !ctrl)
            {
                PerformCapture();
                return true;
            }

            if (ctrl && keyCode == Keys.Z)
            {
                PerformUndo();
                return true;
            }

            if (_arrowMoveEnabled && !_arrowHotkeysRegistered)
            {
                int step = shift ? 10 : 1;
                if (keyCode == Keys.Left)
                {
                    StartArrowMove(-step, 0);
                    return true;
                }
                if (keyCode == Keys.Right)
                {
                    StartArrowMove(step, 0);
                    return true;
                }
                if (keyCode == Keys.Up)
                {
                    StartArrowMove(0, -step);
                    return true;
                }
                if (keyCode == Keys.Down)
                {
                    StartArrowMove(0, step);
                    return true;
                }
            }

            return base.ProcessCmdKey(ref msg, keyData);
        }

        private void OnDateBoxKeyDown(object sender, KeyEventArgs e)
        {
            if (e.KeyCode == Keys.Enter)
            {
                e.SuppressKeyPress = true;
                ActiveControl = null;
                RefreshNextFileLabel();
            }
            else if (e.KeyCode == Keys.Escape)
            {
                e.SuppressKeyPress = true;
                ActiveControl = null;
            }
        }

        private void NudgeFrame(int dx, int dy)
        {
            Rectangle r = _borderForm.CaptureRect;
            r.Offset(dx, dy);
            _borderForm.SetCaptureRect(r);
            _settings.SetCaptureRect(r);
            SyncChildOverlays(r);
            PositionBarRelativeToBorder();
        }

        private void RegisterGlobalHotkeys()
        {
            UnregisterGlobalHotkeys();
            string warning = null;

            if (_settings.CaptureHotkeyKey != Keys.None)
            {
                bool ok = NativeMethods.RegisterHotKey(
                    Handle,
                    HotkeyCaptureId,
                    _settings.CaptureHotkeyModifiers | NativeMethods.MOD_NOREPEAT,
                    (uint)_settings.CaptureHotkeyKey);
                if (!ok)
                {
                    warning = "Hotkey busy: " + AppSettings.FormatHotkey(_settings.CaptureHotkeyModifiers, _settings.CaptureHotkeyKey);
                }
            }

            if (_settings.UndoHotkeyKey != Keys.None)
            {
                bool ok = NativeMethods.RegisterHotKey(
                    Handle,
                    HotkeyUndoId,
                    _settings.UndoHotkeyModifiers | NativeMethods.MOD_NOREPEAT,
                    (uint)_settings.UndoHotkeyKey);
                if (!ok && warning == null)
                {
                    warning = "Undo hotkey busy: " + AppSettings.FormatHotkey(_settings.UndoHotkeyModifiers, _settings.UndoHotkeyKey);
                }
            }

            _persistentWarning = warning;
            if (warning != null)
            {
                ShowTransientStatus(warning, _warning, 0);
            }
            else
            {
                RefreshNextFileLabel();
            }

            ResumeArrowHotkeys();
        }

        private void UnregisterGlobalHotkeys()
        {
            if (IsHandleCreated)
            {
                NativeMethods.UnregisterHotKey(Handle, HotkeyCaptureId);
                NativeMethods.UnregisterHotKey(Handle, HotkeyUndoId);
            }
            UnregisterArrowHotkeys();
        }

        private void OnBorderCaptureRectChanged(object sender, EventArgs e)
        {
            Rectangle rect = _borderForm.CaptureRect;
            _settings.SetCaptureRect(rect);
            SyncChildOverlays(rect);
            PositionBarRelativeToBorder();
        }

        private void SyncChildOverlays(Rectangle captureRect)
        {
            _tintForm.Bounds = captureRect;
            int ghostH = Math.Min(_settings.GhostHeight, captureRect.Height);
            _ghostForm.Bounds = new Rectangle(captureRect.X, captureRect.Y, captureRect.Width, ghostH);
            _sizePresetBtn.Text = string.Format("{0} x {1} \u25BE", captureRect.Width, captureRect.Height);
        }

        private void PositionBarRelativeToBorder()
        {
            Rectangle borderRect = _borderForm.Bounds;
            int barWidth = Math.Max(_barMinWidth, borderRect.Width);
            Screen screen = Screen.FromRectangle(_borderForm.CaptureRect);
            Rectangle work = screen.WorkingArea;

            int barX = borderRect.Left;
            if (barX + barWidth > work.Right)
            {
                barX = work.Right - barWidth;
            }
            if (barX < work.Left)
            {
                barX = work.Left;
            }

            int barY = borderRect.Top - _barHeight - _barGap;
            if (barY < work.Top)
            {
                barY = borderRect.Bottom + _barGap;
                if (barY + _barHeight > work.Bottom)
                {
                    barY = work.Top;
                }
            }

            Bounds = new Rectangle(barX, barY, barWidth, _barHeight);
            LayoutBarControls();
            Invalidate();
        }

        private void ShowOverlays()
        {
            if (_isMinimized)
            {
                return;
            }

            if (_settings.TintOpacity > 0)
            {
                _tintForm.ShowNoActivate();
            }
            else
            {
                _tintForm.HideNoActivate();
            }

            if (_settings.GhostEnabled && _ghostForm.HasImage)
            {
                _ghostForm.ShowNoActivate();
            }
            else
            {
                _ghostForm.HideNoActivate();
            }

            _borderForm.ShowNoActivate();
            TopMost = true;
        }

        private void HideOverlays()
        {
            _tintForm.HideNoActivate();
            _ghostForm.HideNoActivate();
            _borderForm.HideNoActivate();
        }

        private void MinimizeAll()
        {
            SuspendArrowHotkeys();
            _isMinimized = true;
            HideOverlays();
            WindowState = FormWindowState.Minimized;
        }

        internal static int ComputeHoldArrowStep(int elapsedMs)
        {
            if (elapsedMs < 260)
            {
                return 0;
            }
            if (elapsedMs < 650)
            {
                return 2;
            }
            if (elapsedMs < 1200)
            {
                return 6;
            }
            return 14;
        }

        private void UpdateArrowMoveButtonVisual()
        {
            if (_arrowMoveEnabled)
            {
                _arrowMoveBtn.Text = "Arrows: ON";
                _arrowMoveBtn.BackColor = _accent;
                _arrowMoveBtn.FlatAppearance.BorderColor = _accent;
                _arrowMoveBtn.FlatAppearance.MouseOverBackColor = Color.FromArgb(71, 82, 196);
            }
            else
            {
                _arrowMoveBtn.Text = "Arrows";
                _arrowMoveBtn.BackColor = _surface;
                _arrowMoveBtn.FlatAppearance.BorderColor = _border;
                _arrowMoveBtn.FlatAppearance.MouseOverBackColor = _surfaceHover;
            }
        }

        private void SuspendArrowHotkeys()
        {
            _arrowMoveTimer.Stop();
            UnregisterArrowHotkeys();
        }

        private void ResumeArrowHotkeys()
        {
            if (_arrowMoveEnabled && !_isMinimized && IsHandleCreated && (_dateBox == null || !_dateBox.Focused))
            {
                RegisterArrowHotkeys();
            }
        }

        private void SetArrowMoveEnabled(bool enabled)
        {
            if (_arrowMoveEnabled == enabled)
            {
                return;
            }

            _arrowMoveEnabled = enabled;
            _settings.ArrowMoveEnabled = enabled;
            _settings.Save();
            UpdateArrowMoveButtonVisual();

            if (enabled)
            {
                ActiveControl = null;
                ResumeArrowHotkeys();
                ShowTransientStatus("Arrows ON (sticky; 1px tap, hold=fast)", _accent, 2600);
            }
            else
            {
                SuspendArrowHotkeys();
                _settings.SetCaptureRect(_borderForm.CaptureRect);
                _settings.Save();
                RefreshNextFileLabel();
            }
        }

        private void RegisterArrowHotkeys()
        {
            UnregisterArrowHotkeys();
            if (!IsHandleCreated)
            {
                return;
            }

            bool okL = NativeMethods.RegisterHotKey(Handle, HotkeyArrowLeftId, NativeMethods.MOD_NOREPEAT, (uint)Keys.Left);
            bool okU = NativeMethods.RegisterHotKey(Handle, HotkeyArrowUpId, NativeMethods.MOD_NOREPEAT, (uint)Keys.Up);
            bool okR = NativeMethods.RegisterHotKey(Handle, HotkeyArrowRightId, NativeMethods.MOD_NOREPEAT, (uint)Keys.Right);
            bool okD = NativeMethods.RegisterHotKey(Handle, HotkeyArrowDownId, NativeMethods.MOD_NOREPEAT, (uint)Keys.Down);

            if (okL && okU && okR && okD)
            {
                _arrowHotkeysRegistered = true;
            }
            else
            {
                UnregisterArrowHotkeys();
            }
        }

        private void UnregisterArrowHotkeys()
        {
            if (IsHandleCreated)
            {
                NativeMethods.UnregisterHotKey(Handle, HotkeyArrowLeftId);
                NativeMethods.UnregisterHotKey(Handle, HotkeyArrowUpId);
                NativeMethods.UnregisterHotKey(Handle, HotkeyArrowRightId);
                NativeMethods.UnregisterHotKey(Handle, HotkeyArrowDownId);
            }
            _arrowHotkeysRegistered = false;
        }

        private void StartArrowMove(int dx, int dy)
        {
            NudgeFrame(dx, dy);
            if (!_arrowMoveTimer.Enabled)
            {
                _arrowHoldStartTick = Environment.TickCount;
                _arrowMoveTimer.Start();
            }
        }

        private void OnArrowMoveTimerTick(object sender, EventArgs e)
        {
            if (!_arrowMoveEnabled)
            {
                _arrowMoveTimer.Stop();
                return;
            }

            bool left = NativeMethods.IsKeyDown((int)Keys.Left);
            bool right = NativeMethods.IsKeyDown((int)Keys.Right);
            bool up = NativeMethods.IsKeyDown((int)Keys.Up);
            bool down = NativeMethods.IsKeyDown((int)Keys.Down);

            if (!left && !right && !up && !down)
            {
                _arrowMoveTimer.Stop();
                _settings.SetCaptureRect(_borderForm.CaptureRect);
                _settings.Save();
                return;
            }

            int elapsed = unchecked(Environment.TickCount - _arrowHoldStartTick);
            int step = ComputeHoldArrowStep(elapsed);
            if (step <= 0)
            {
                return;
            }

            int dx = (right ? step : 0) - (left ? step : 0);
            int dy = (down ? step : 0) - (up ? step : 0);
            if (dx != 0 || dy != 0)
            {
                NudgeFrame(dx, dy);
            }
        }

        private void OnBarMouseDown(object sender, MouseEventArgs e)
        {
            if (e.Button != MouseButtons.Left)
            {
                return;
            }
            _isDraggingBar = true;
            _dragStartScreen = Cursor.Position;
            _dragStartCaptureRect = _borderForm.CaptureRect;
        }

        private void OnBarMouseMove(object sender, MouseEventArgs e)
        {
            if (!_isDraggingBar)
            {
                return;
            }
            Point now = Cursor.Position;
            int dx = now.X - _dragStartScreen.X;
            int dy = now.Y - _dragStartScreen.Y;
            Rectangle next = new Rectangle(
                _dragStartCaptureRect.X + dx,
                _dragStartCaptureRect.Y + dy,
                _dragStartCaptureRect.Width,
                _dragStartCaptureRect.Height);
            _borderForm.SetCaptureRect(next);
            _settings.SetCaptureRect(next);
            SyncChildOverlays(next);
            PositionBarRelativeToBorder();
        }

        private void OnBarMouseUp(object sender, MouseEventArgs e)
        {
            if (e.Button == MouseButtons.Left)
            {
                _isDraggingBar = false;
            }
        }

        private void PerformCapture()
        {
            if (_isCapturing || _isMinimized)
            {
                return;
            }

            _isCapturing = true;
            try
            {
                Rectangle captureRect = _borderForm.CaptureRect;
                string datePrefix = CaptureEngine.SanitizeDatePrefix(_dateBox.Text, _settings.UseDotDateFormat);
                CaptureTarget target = CaptureEngine.GetNextFilePath(_settings.SaveFolder, datePrefix);

                // Hide click-through interior overlays without stealing focus
                _tintForm.HideNoActivate();
                _ghostForm.HideNoActivate();

                // Flush DWM twice so composited frame is guaranteed free of tint/ghost
                NativeMethods.DwmFlush();
                NativeMethods.DwmFlush();

                Bitmap captured = null;
                try
                {
                    captured = CaptureEngine.CaptureRegion(captureRect);
                }
                finally
                {
                    // Immediately restore overlays without stealing focus from Discord
                    if (_settings.TintOpacity > 0)
                    {
                        _tintForm.ShowNoActivate();
                    }
                    if (_settings.GhostEnabled && _ghostForm.HasImage)
                    {
                        _ghostForm.ShowNoActivate();
                    }
                }

                using (captured)
                {
                    captured.Save(target.FilePath, ImageFormat.Png);

                    Bitmap prevGhost = _ghostForm.CloneCurrentStrip();
                    _undoHistory.Push(target.FilePath, prevGhost);

                    Bitmap newStrip = CaptureEngine.ExtractBottomStrip(captured, _settings.GhostHeight);
                    _ghostForm.SetStripImage(newStrip);
                    if (_settings.GhostEnabled && _ghostForm.HasImage)
                    {
                        _ghostForm.ShowNoActivate();
                    }
                }

                if (_settings.SoundEnabled)
                {
                    CaptureEngine.PlayShutterClick();
                }

                _borderForm.Flash(_success, 260);
                UpdateUndoButtonState();
                ShowTransientStatus("Saved " + target.FileName, _success, 1800);
            }
            catch (Exception ex)
            {
                _borderForm.Flash(_danger, 350);
                ShowTransientStatus("Error: " + ex.Message, _danger, 3500);
            }
            finally
            {
                _isCapturing = false;
            }
        }

        private void PerformUndo()
        {
            if (_undoHistory.Count == 0)
            {
                return;
            }

            UndoRecord rec = _undoHistory.Pop();
            if (rec == null)
            {
                return;
            }

            try
            {
                string fileName = Path.GetFileName(rec.FilePath);
                bool deleted = NativeMethods.SendToRecycleBin(rec.FilePath);

                Bitmap restoredStrip = rec.TakeGhostStrip();
                _ghostForm.SetStripImage(restoredStrip);
                if (_settings.GhostEnabled && _ghostForm.HasImage && !_isMinimized)
                {
                    _ghostForm.ShowNoActivate();
                }
                else
                {
                    _ghostForm.HideNoActivate();
                }

                UpdateUndoButtonState();
                _borderForm.Flash(_warning, 260);
                if (deleted)
                {
                    ShowTransientStatus("Undid " + fileName, _warning, 2000);
                }
                else
                {
                    ShowTransientStatus("Missing: " + fileName, _warning, 2000);
                }
            }
            finally
            {
                rec.Dispose();
            }
        }

        private void ChooseFolder()
        {
            using (FolderBrowserDialog dlg = new FolderBrowserDialog())
            {
                dlg.Description = "Choose folder to save screenshots:";
                dlg.ShowNewFolderButton = true;
                if (Directory.Exists(_settings.SaveFolder))
                {
                    dlg.SelectedPath = _settings.SaveFolder;
                }
                if (dlg.ShowDialog(this) == DialogResult.OK && !string.IsNullOrEmpty(dlg.SelectedPath))
                {
                    _settings.SaveFolder = dlg.SelectedPath;
                    _settings.Save();
                    UpdateFolderButtonText();
                    RefreshNextFileLabel();
                }
            }
        }

        private void OpenSaveFolder()
        {
            try
            {
                if (!Directory.Exists(_settings.SaveFolder))
                {
                    Directory.CreateDirectory(_settings.SaveFolder);
                }
                Process.Start("explorer.exe", _settings.SaveFolder);
            }
            catch (Exception ex)
            {
                ShowTransientStatus("Open failed: " + ex.Message, _danger, 3000);
            }
        }

        private void StepDate(int deltaDays)
        {
            DateTime dt;
            if (!DateTime.TryParseExact(
                _dateBox.Text.Trim(),
                new string[] { "yyyy-MM-dd", "yyyy.MM.dd" },
                System.Globalization.CultureInfo.InvariantCulture,
                System.Globalization.DateTimeStyles.None,
                out dt))
            {
                dt = DateTime.Today;
            }
            dt = dt.AddDays(deltaDays);
            _dateBox.Text = dt.ToString(_settings.GetDateFormatString());
        }

        private void UpdateDateFormatButtonVisual()
        {
            if (_settings.UseDotDateFormat)
            {
                _dateFmtBtn.Text = "YYYY.MM.DD";
                _dateFmtBtn.BackColor = _accent;
                _dateFmtBtn.FlatAppearance.BorderColor = _accent;
                _dateFmtBtn.FlatAppearance.MouseOverBackColor = Color.FromArgb(71, 82, 196);
            }
            else
            {
                _dateFmtBtn.Text = "YYYY-MM-DD";
                _dateFmtBtn.BackColor = _surface;
                _dateFmtBtn.FlatAppearance.BorderColor = _border;
                _dateFmtBtn.FlatAppearance.MouseOverBackColor = _surfaceHover;
            }
        }

        private void ToggleDateFormat()
        {
            _settings.UseDotDateFormat = !_settings.UseDotDateFormat;
            _settings.Save();
            UpdateDateFormatButtonVisual();
            _dateBox.Text = CaptureEngine.ConvertDateFormat(_dateBox.Text, _settings.UseDotDateFormat);
            RefreshNextFileLabel();
        }

        private void OnGhostCheckChanged(object sender, EventArgs e)
        {
            _settings.GhostEnabled = _ghostCheck.Checked;
            _settings.Save();
            if (_settings.GhostEnabled && _ghostForm.HasImage && !_isMinimized)
            {
                _ghostForm.ShowNoActivate();
            }
            else
            {
                _ghostForm.HideNoActivate();
            }
        }

        private void CycleTintOpacity()
        {
            int nextIndex = 0;
            for (int i = 0; i < _tintPresets.Length; i++)
            {
                if (_tintPresets[i] > _settings.TintOpacity)
                {
                    nextIndex = i;
                    break;
                }
            }
            _settings.TintOpacity = _tintPresets[nextIndex];
            _settings.Save();
            ApplyTintSetting();
        }

        private void ApplyTintSetting()
        {
            _tintForm.SetTintOpacity(_settings.TintOpacity);
            UpdateTintButtonText();
            if (_settings.TintOpacity > 0 && !_isMinimized)
            {
                _tintForm.ShowNoActivate();
            }
            else
            {
                _tintForm.HideNoActivate();
            }
        }

        private void OpenSettingsDialog()
        {
            SuspendArrowHotkeys();
            UnregisterGlobalHotkeys();
            try
            {
                using (SettingsDialog dlg = new SettingsDialog(_settings))
                {
                    if (dlg.ShowDialog(this) == DialogResult.OK)
                    {
                        _settings.CaptureHotkeyModifiers = dlg.CaptureHotkeyModifiers;
                        _settings.CaptureHotkeyKey = dlg.CaptureHotkeyKey;
                        _settings.UndoHotkeyModifiers = dlg.UndoHotkeyModifiers;
                        _settings.UndoHotkeyKey = dlg.UndoHotkeyKey;
                        _settings.TintOpacity = dlg.TintOpacity;
                        _settings.GhostHeight = dlg.GhostHeight;
                        _settings.SoundEnabled = dlg.SoundEnabled;
                        _settings.Save();

                        ApplyTintSetting();
                        SyncChildOverlays(_borderForm.CaptureRect);
                        UpdateCaptureButtonText();
                        UpdateUndoTooltip();
                        ApplyDpiLayout();
                        PositionBarRelativeToBorder();
                    }
                }
            }
            finally
            {
                RegisterGlobalHotkeys();
            }
        }

        private void UpdateCaptureButtonText()
        {
            string hk = AppSettings.FormatHotkey(_settings.CaptureHotkeyModifiers, _settings.CaptureHotkeyKey);
            _captureBtn.Text = "Capture (" + hk + ")";
            _toolTip.SetToolTip(_captureBtn, "Capture region (" + hk + " globally, or Enter when bar is focused)");
        }

        private void UpdateUndoTooltip()
        {
            string hk = AppSettings.FormatHotkey(_settings.UndoHotkeyModifiers, _settings.UndoHotkeyKey);
            if (_settings.UndoHotkeyKey != Keys.None)
            {
                _toolTip.SetToolTip(_undoBtn, "Undo last capture (" + hk + " globally, or Ctrl+Z)");
            }
            else
            {
                _toolTip.SetToolTip(_undoBtn, "Undo last capture (Ctrl+Z)");
            }
        }

        private void UpdateUndoButtonState()
        {
            _undoBtn.Enabled = _undoHistory.Count > 0;
            _undoBtn.ForeColor = _undoBtn.Enabled ? _text : Color.FromArgb(110, 114, 120);
        }

        private void UpdateTintButtonText()
        {
            _tintBtn.Text = string.Format("Tint {0}%", _settings.TintOpacity);
        }

        private void UpdateFolderButtonText()
        {
            string leaf = Path.GetFileName(_settings.SaveFolder.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar));
            if (string.IsNullOrEmpty(leaf))
            {
                leaf = _settings.SaveFolder;
            }
            _folderBtn.Text = "Folder: " + leaf;
            _toolTip.SetToolTip(_folderBtn, _settings.SaveFolder + " (click to change)");
        }

        private void RefreshNextFileLabel()
        {
            if (_persistentWarning != null && _statusTimer.Enabled == false)
            {
                _nextLabel.ForeColor = _warning;
                _nextLabel.Text = _persistentWarning;
                _toolTip.SetToolTip(_nextLabel, _persistentWarning);
                return;
            }

            string prefix = CaptureEngine.SanitizeDatePrefix(_dateBox.Text, _settings.UseDotDateFormat);
            int nextNum = CaptureEngine.GetNextNumber(_settings.SaveFolder, prefix);
            string fileName = CaptureEngine.BuildFileName(prefix, nextNum);
            _nextLabel.ForeColor = _muted;
            _nextLabel.Text = "Next: " + fileName;
            _toolTip.SetToolTip(_nextLabel, "Next file: " + fileName);
        }

        private void ShowTransientStatus(string message, Color color, int durationMs)
        {
            _statusTimer.Stop();
            _nextLabel.ForeColor = color;
            _nextLabel.Text = message;
            _toolTip.SetToolTip(_nextLabel, message);
            if (durationMs > 0)
            {
                _statusTimer.Interval = durationMs;
                _statusTimer.Start();
            }
        }

        private void OnStatusTimerTick(object sender, EventArgs e)
        {
            _statusTimer.Stop();
            RefreshNextFileLabel();
        }

        private sealed class DarkMenuColorTable : ProfessionalColorTable
        {
            private readonly Color _menuBg;
            private readonly Color _menuHover;
            private readonly Color _menuBorder;

            public DarkMenuColorTable(Color menuBg, Color menuHover, Color menuBorder)
            {
                _menuBg = menuBg;
                _menuHover = menuHover;
                _menuBorder = menuBorder;
            }

            public override Color ToolStripDropDownBackground
            {
                get { return _menuBg; }
            }

            public override Color MenuBorder
            {
                get { return _menuBorder; }
            }

            public override Color MenuItemBorder
            {
                get { return _menuHover; }
            }

            public override Color MenuItemSelected
            {
                get { return _menuHover; }
            }

            public override Color MenuItemSelectedGradientBegin
            {
                get { return _menuHover; }
            }

            public override Color MenuItemSelectedGradientEnd
            {
                get { return _menuHover; }
            }

            public override Color SeparatorDark
            {
                get { return _menuBorder; }
            }

            public override Color SeparatorLight
            {
                get { return _menuBg; }
            }

            public override Color ImageMarginGradientBegin
            {
                get { return _menuBg; }
            }

            public override Color ImageMarginGradientMiddle
            {
                get { return _menuBg; }
            }

            public override Color ImageMarginGradientEnd
            {
                get { return _menuBg; }
            }
        }
    }
}
