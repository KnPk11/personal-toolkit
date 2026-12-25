using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

namespace SnapFrame
{
    internal sealed class TintOverlayForm : Form
    {
        public TintOverlayForm()
        {
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            TopMost = true;
            AutoScaleMode = AutoScaleMode.None;
            StartPosition = FormStartPosition.Manual;
            BackColor = Color.FromArgb(0, 150, 220);
            Opacity = 0.12;
        }

        protected override bool ShowWithoutActivation
        {
            get { return true; }
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.ExStyle |= NativeMethods.WS_EX_LAYERED
                            | NativeMethods.WS_EX_TRANSPARENT
                            | NativeMethods.WS_EX_TOOLWINDOW
                            | NativeMethods.WS_EX_NOACTIVATE;
                return cp;
            }
        }

        public void SetTintOpacity(int percent)
        {
            if (percent < 0) percent = 0;
            if (percent > 40) percent = 40;
            Opacity = percent / 100.0;
        }

        public void ShowNoActivate()
        {
            if (!IsHandleCreated)
            {
                CreateHandle();
            }
            NativeMethods.ShowWindow(Handle, NativeMethods.SW_SHOWNOACTIVATE);
            NativeMethods.SetWindowPos(
                Handle,
                NativeMethods.HWND_TOPMOST,
                0, 0, 0, 0,
                NativeMethods.SWP_NOMOVE | NativeMethods.SWP_NOSIZE | NativeMethods.SWP_NOACTIVATE);
        }

        public void HideNoActivate()
        {
            if (IsHandleCreated)
            {
                NativeMethods.ShowWindow(Handle, NativeMethods.SW_HIDE);
            }
        }
    }

    internal sealed class GhostStripForm : Form
    {
        private Bitmap _stripBitmap;

        public bool HasImage
        {
            get { return _stripBitmap != null; }
        }

        public GhostStripForm()
        {
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            TopMost = true;
            AutoScaleMode = AutoScaleMode.None;
            StartPosition = FormStartPosition.Manual;
            BackColor = Color.Black;
            Opacity = 0.42;
            DoubleBuffered = true;
        }

        protected override bool ShowWithoutActivation
        {
            get { return true; }
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.ExStyle |= NativeMethods.WS_EX_LAYERED
                            | NativeMethods.WS_EX_TRANSPARENT
                            | NativeMethods.WS_EX_TOOLWINDOW
                            | NativeMethods.WS_EX_NOACTIVATE;
                return cp;
            }
        }

        public void SetStripImage(Bitmap newStrip)
        {
            if (_stripBitmap != null)
            {
                _stripBitmap.Dispose();
                _stripBitmap = null;
            }
            _stripBitmap = newStrip;
            Invalidate();
        }

        public Bitmap CloneCurrentStrip()
        {
            return CaptureEngine.CloneBitmap(_stripBitmap);
        }

        public void ShowNoActivate()
        {
            if (!IsHandleCreated)
            {
                CreateHandle();
            }
            NativeMethods.ShowWindow(Handle, NativeMethods.SW_SHOWNOACTIVATE);
            NativeMethods.SetWindowPos(
                Handle,
                NativeMethods.HWND_TOPMOST,
                0, 0, 0, 0,
                NativeMethods.SWP_NOMOVE | NativeMethods.SWP_NOSIZE | NativeMethods.SWP_NOACTIVATE);
        }

        public void HideNoActivate()
        {
            if (IsHandleCreated)
            {
                NativeMethods.ShowWindow(Handle, NativeMethods.SW_HIDE);
            }
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            if (_stripBitmap != null)
            {
                e.Graphics.InterpolationMode = InterpolationMode.NearestNeighbor;
                e.Graphics.DrawImage(_stripBitmap, 0, 0, Math.Min(Width, _stripBitmap.Width), Height);
            }

            using (Pen dashPen = new Pen(Color.FromArgb(0, 212, 255), 1))
            {
                dashPen.DashStyle = DashStyle.Dash;
                e.Graphics.DrawLine(dashPen, 0, Height - 1, Width, Height - 1);
            }
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing && _stripBitmap != null)
            {
                _stripBitmap.Dispose();
                _stripBitmap = null;
            }
            base.Dispose(disposing);
        }
    }

    internal sealed class BorderFrameForm : Form
    {
        public const int BorderThickness = 6;
        private const int CornerZone = 18;
        private const int CornerBracketLen = 14;

        private static readonly Color IdleAccent = Color.FromArgb(0, 184, 217);
        private static readonly Color IdleBracket = Color.FromArgb(88, 224, 250);
        private static readonly Color OuterContrast = Color.FromArgb(20, 22, 26);

        private Color _activeAccent = IdleAccent;
        private Color _activeBracket = IdleBracket;
        private readonly Timer _flashTimer;
        private bool _suppressEvents;

        public event EventHandler CaptureRectChanged;

        public BorderFrameForm()
        {
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            TopMost = true;
            AutoScaleMode = AutoScaleMode.None;
            StartPosition = FormStartPosition.Manual;
            BackColor = OuterContrast;
            DoubleBuffered = true;
            MinimumSize = new Size(
                AppSettings.MinCaptureWidth + BorderThickness * 2,
                AppSettings.MinCaptureHeight + BorderThickness * 2);

            _flashTimer = new Timer();
            _flashTimer.Tick += OnFlashTimerTick;
        }

        protected override bool ShowWithoutActivation
        {
            get { return true; }
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.ExStyle |= NativeMethods.WS_EX_TOOLWINDOW | NativeMethods.WS_EX_NOACTIVATE;
                return cp;
            }
        }

        public Rectangle CaptureRect
        {
            get
            {
                return new Rectangle(
                    Left + BorderThickness,
                    Top + BorderThickness,
                    Math.Max(AppSettings.MinCaptureWidth, Width - BorderThickness * 2),
                    Math.Max(AppSettings.MinCaptureHeight, Height - BorderThickness * 2));
            }
        }

        public void SetCaptureRect(Rectangle rect)
        {
            _suppressEvents = true;
            try
            {
                Rectangle outer = new Rectangle(
                    rect.X - BorderThickness,
                    rect.Y - BorderThickness,
                    rect.Width + BorderThickness * 2,
                    rect.Height + BorderThickness * 2);
                Bounds = outer;
                UpdateHollowRegion();
                Invalidate();
            }
            finally
            {
                _suppressEvents = false;
            }
        }

        public void Flash(Color flashColor, int durationMs)
        {
            _flashTimer.Stop();
            _activeAccent = flashColor;
            _activeBracket = ControlPaint.Light(flashColor, 0.35f);
            Invalidate();
            _flashTimer.Interval = Math.Max(80, durationMs);
            _flashTimer.Start();
        }

        private void OnFlashTimerTick(object sender, EventArgs e)
        {
            _flashTimer.Stop();
            _activeAccent = IdleAccent;
            _activeBracket = IdleBracket;
            Invalidate();
        }

        private void UpdateHollowRegion()
        {
            if (Width <= BorderThickness * 2 || Height <= BorderThickness * 2)
            {
                return;
            }

            Region outerRegion = new Region(new Rectangle(0, 0, Width, Height));
            outerRegion.Exclude(new Rectangle(
                BorderThickness,
                BorderThickness,
                Width - BorderThickness * 2,
                Height - BorderThickness * 2));

            Region oldRegion = Region;
            Region = outerRegion;
            if (oldRegion != null)
            {
                oldRegion.Dispose();
            }
        }

        protected override void OnResize(EventArgs e)
        {
            base.OnResize(e);
            UpdateHollowRegion();
            Invalidate();
            if (!_suppressEvents)
            {
                EventHandler handler = CaptureRectChanged;
                if (handler != null)
                {
                    handler(this, EventArgs.Empty);
                }
            }
        }

        protected override void OnLocationChanged(EventArgs e)
        {
            base.OnLocationChanged(e);
            if (!_suppressEvents)
            {
                EventHandler handler = CaptureRectChanged;
                if (handler != null)
                {
                    handler(this, EventArgs.Empty);
                }
            }
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            int w = Width;
            int h = Height;

            // Outer dark contrast line so border pops on light backgrounds
            using (Pen outerPen = new Pen(OuterContrast, 1))
            {
                g.DrawRectangle(outerPen, 0, 0, w - 1, h - 1);
            }

            // Inner mid ring fill for clean grab target
            using (Pen midPen = new Pen(Color.FromArgb(40, 44, 52), 3))
            {
                g.DrawRectangle(midPen, 2, 2, w - 5, h - 5);
            }

            // Crisp 2px accent border directly hugging the capture rect (outside it)
            using (Pen accentPen = new Pen(_activeAccent, 2))
            {
                g.DrawRectangle(accentPen, BorderThickness - 1, BorderThickness - 1,
                    w - (BorderThickness - 1) * 2 - 1, h - (BorderThickness - 1) * 2 - 1);
            }

            // Bright corner L-brackets
            using (Pen bracketPen = new Pen(_activeBracket, 2))
            {
                int len = Math.Min(CornerBracketLen, Math.Min(w, h) / 4);
                int l = BorderThickness - 2;
                int t = BorderThickness - 2;
                int r = w - BorderThickness + 1;
                int b = h - BorderThickness + 1;

                // Top-left
                g.DrawLine(bracketPen, l, t, l + len, t);
                g.DrawLine(bracketPen, l, t, l, t + len);
                // Top-right
                g.DrawLine(bracketPen, r - len, t, r, t);
                g.DrawLine(bracketPen, r, t, r, t + len);
                // Bottom-left
                g.DrawLine(bracketPen, l, b, l + len, b);
                g.DrawLine(bracketPen, l, b - len, l, b);
                // Bottom-right
                g.DrawLine(bracketPen, r - len, b, r, b);
                g.DrawLine(bracketPen, r, b - len, r, b);
            }
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == NativeMethods.WM_NCHITTEST)
            {
                int lp = m.LParam.ToInt32();
                int screenX = (short)(lp & 0xFFFF);
                int screenY = (short)((lp >> 16) & 0xFFFF);
                Point pt = PointToClient(new Point(screenX, screenY));

                bool left = pt.X <= CornerZone;
                bool right = pt.X >= Width - CornerZone;
                bool top = pt.Y <= CornerZone;
                bool bottom = pt.Y >= Height - CornerZone;

                bool onEdgeLeft = pt.X <= BorderThickness + 1;
                bool onEdgeRight = pt.X >= Width - BorderThickness - 2;
                bool onEdgeTop = pt.Y <= BorderThickness + 1;
                bool onEdgeBottom = pt.Y >= Height - BorderThickness - 2;

                if (top && left && (onEdgeTop || onEdgeLeft))
                {
                    m.Result = new IntPtr(NativeMethods.HTTOPLEFT);
                    return;
                }
                if (top && right && (onEdgeTop || onEdgeRight))
                {
                    m.Result = new IntPtr(NativeMethods.HTTOPRIGHT);
                    return;
                }
                if (bottom && left && (onEdgeBottom || onEdgeLeft))
                {
                    m.Result = new IntPtr(NativeMethods.HTBOTTOMLEFT);
                    return;
                }
                if (bottom && right && (onEdgeBottom || onEdgeRight))
                {
                    m.Result = new IntPtr(NativeMethods.HTBOTTOMRIGHT);
                    return;
                }
                if (onEdgeLeft)
                {
                    m.Result = new IntPtr(NativeMethods.HTLEFT);
                    return;
                }
                if (onEdgeRight)
                {
                    m.Result = new IntPtr(NativeMethods.HTRIGHT);
                    return;
                }
                if (onEdgeTop)
                {
                    m.Result = new IntPtr(NativeMethods.HTTOP);
                    return;
                }
                if (onEdgeBottom)
                {
                    m.Result = new IntPtr(NativeMethods.HTBOTTOM);
                    return;
                }
            }

            base.WndProc(ref m);
        }

        public void ShowNoActivate()
        {
            if (!IsHandleCreated)
            {
                CreateHandle();
            }
            NativeMethods.ShowWindow(Handle, NativeMethods.SW_SHOWNOACTIVATE);
            NativeMethods.SetWindowPos(
                Handle,
                NativeMethods.HWND_TOPMOST,
                0, 0, 0, 0,
                NativeMethods.SWP_NOMOVE | NativeMethods.SWP_NOSIZE | NativeMethods.SWP_NOACTIVATE);
        }

        public void HideNoActivate()
        {
            if (IsHandleCreated)
            {
                NativeMethods.ShowWindow(Handle, NativeMethods.SW_HIDE);
            }
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                _flashTimer.Stop();
                _flashTimer.Dispose();
                if (Region != null)
                {
                    Region r = Region;
                    Region = null;
                    r.Dispose();
                }
            }
            base.Dispose(disposing);
        }
    }
}
