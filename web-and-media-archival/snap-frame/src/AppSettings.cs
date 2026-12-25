using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Text;
using System.Windows.Forms;

namespace SnapFrame
{
    internal sealed class AppSettings
    {
        public string SaveFolder { get; set; }
        public int CaptureX { get; set; }
        public int CaptureY { get; set; }
        public int CaptureWidth { get; set; }
        public int CaptureHeight { get; set; }
        public int TintOpacity { get; set; }
        public bool GhostEnabled { get; set; }
        public int GhostHeight { get; set; }
        public bool SoundEnabled { get; set; }
        public bool ArrowMoveEnabled { get; set; }
        public bool UseDotDateFormat { get; set; }
        public uint CaptureHotkeyModifiers { get; set; }
        public Keys CaptureHotkeyKey { get; set; }
        public uint UndoHotkeyModifiers { get; set; }
        public Keys UndoHotkeyKey { get; set; }

        public const int MinCaptureWidth = 120;
        public const int MinCaptureHeight = 80;

        public AppSettings()
        {
            SaveFolder = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                "Discord Captures");
            CaptureX = 200;
            CaptureY = 160;
            CaptureWidth = 750;
            CaptureHeight = 1050;
            TintOpacity = 12;
            GhostEnabled = true;
            GhostHeight = 36;
            SoundEnabled = true;
            ArrowMoveEnabled = false;
            UseDotDateFormat = false;
            CaptureHotkeyModifiers = 0;
            CaptureHotkeyKey = Keys.F9;
            UndoHotkeyModifiers = NativeMethods.MOD_SHIFT;
            UndoHotkeyKey = Keys.F9;
        }

        public string GetDateFormatString()
        {
            return UseDotDateFormat ? "yyyy.MM.dd" : "yyyy-MM-dd";
        }

        public Rectangle GetCaptureRect()
        {
            int w = Math.Max(MinCaptureWidth, CaptureWidth);
            int h = Math.Max(MinCaptureHeight, CaptureHeight);
            return new Rectangle(CaptureX, CaptureY, w, h);
        }

        public void SetCaptureRect(Rectangle rect)
        {
            CaptureX = rect.X;
            CaptureY = rect.Y;
            CaptureWidth = Math.Max(MinCaptureWidth, rect.Width);
            CaptureHeight = Math.Max(MinCaptureHeight, rect.Height);
        }

        public static string DefaultSettingsPath
        {
            get
            {
                return Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "settings.ini");
            }
        }

        public static AppSettings Load()
        {
            return LoadFrom(DefaultSettingsPath);
        }

        public static AppSettings LoadFrom(string path)
        {
            AppSettings s = new AppSettings();
            if (!File.Exists(path))
            {
                return s;
            }

            try
            {
                string[] lines = File.ReadAllLines(path, Encoding.UTF8);
                for (int i = 0; i < lines.Length; i++)
                {
                    string line = lines[i].Trim();
                    if (line.Length == 0 || line.StartsWith("#") || line.StartsWith(";"))
                    {
                        continue;
                    }

                    int eq = line.IndexOf('=');
                    if (eq <= 0)
                    {
                        continue;
                    }

                    string key = line.Substring(0, eq).Trim();
                    string val = line.Substring(eq + 1).Trim();
                    ApplySetting(s, key, val);
                }
            }
            catch
            {
                // Return defaults on unreadable INI
            }

            s.TintOpacity = Clamp(s.TintOpacity, 0, 40);
            s.GhostHeight = Clamp(s.GhostHeight, 20, 100);
            s.CaptureWidth = Math.Max(MinCaptureWidth, s.CaptureWidth);
            s.CaptureHeight = Math.Max(MinCaptureHeight, s.CaptureHeight);
            s.SetCaptureRect(ClampRectToVirtualScreen(s.GetCaptureRect()));
            return s;
        }

        private static void ApplySetting(AppSettings s, string key, string val)
        {
            int iv;
            uint uv;
            bool bv;

            if (string.Equals(key, "SaveFolder", StringComparison.OrdinalIgnoreCase))
            {
                if (val.Length > 0)
                {
                    s.SaveFolder = val;
                }
            }
            else if (string.Equals(key, "CaptureX", StringComparison.OrdinalIgnoreCase))
            {
                if (int.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out iv))
                {
                    s.CaptureX = iv;
                }
            }
            else if (string.Equals(key, "CaptureY", StringComparison.OrdinalIgnoreCase))
            {
                if (int.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out iv))
                {
                    s.CaptureY = iv;
                }
            }
            else if (string.Equals(key, "CaptureWidth", StringComparison.OrdinalIgnoreCase))
            {
                if (int.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out iv))
                {
                    s.CaptureWidth = iv;
                }
            }
            else if (string.Equals(key, "CaptureHeight", StringComparison.OrdinalIgnoreCase))
            {
                if (int.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out iv))
                {
                    s.CaptureHeight = iv;
                }
            }
            else if (string.Equals(key, "TintOpacity", StringComparison.OrdinalIgnoreCase))
            {
                if (int.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out iv))
                {
                    s.TintOpacity = iv;
                }
            }
            else if (string.Equals(key, "GhostEnabled", StringComparison.OrdinalIgnoreCase))
            {
                if (bool.TryParse(val, out bv))
                {
                    s.GhostEnabled = bv;
                }
            }
            else if (string.Equals(key, "GhostHeight", StringComparison.OrdinalIgnoreCase))
            {
                if (int.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out iv))
                {
                    s.GhostHeight = iv;
                }
            }
            else if (string.Equals(key, "SoundEnabled", StringComparison.OrdinalIgnoreCase))
            {
                if (bool.TryParse(val, out bv))
                {
                    s.SoundEnabled = bv;
                }
            }
            else if (string.Equals(key, "ArrowMoveEnabled", StringComparison.OrdinalIgnoreCase))
            {
                if (bool.TryParse(val, out bv))
                {
                    s.ArrowMoveEnabled = bv;
                }
            }
            else if (string.Equals(key, "UseDotDateFormat", StringComparison.OrdinalIgnoreCase))
            {
                if (bool.TryParse(val, out bv))
                {
                    s.UseDotDateFormat = bv;
                }
            }
            else if (string.Equals(key, "CaptureHotkeyModifiers", StringComparison.OrdinalIgnoreCase))
            {
                if (uint.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out uv))
                {
                    s.CaptureHotkeyModifiers = uv;
                }
            }
            else if (string.Equals(key, "CaptureHotkeyKey", StringComparison.OrdinalIgnoreCase))
            {
                Keys k;
                if (TryParseKey(val, out k))
                {
                    s.CaptureHotkeyKey = k;
                }
            }
            else if (string.Equals(key, "UndoHotkeyModifiers", StringComparison.OrdinalIgnoreCase))
            {
                if (uint.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out uv))
                {
                    s.UndoHotkeyModifiers = uv;
                }
            }
            else if (string.Equals(key, "UndoHotkeyKey", StringComparison.OrdinalIgnoreCase))
            {
                Keys k;
                if (TryParseKey(val, out k))
                {
                    s.UndoHotkeyKey = k;
                }
            }
        }

        public void Save()
        {
            SaveTo(DefaultSettingsPath);
        }

        public void SaveTo(string path)
        {
            StringBuilder sb = new StringBuilder();
            sb.AppendLine("; SnapFrame settings");
            sb.AppendLine("SaveFolder=" + (SaveFolder ?? ""));
            sb.AppendLine("CaptureX=" + CaptureX.ToString(CultureInfo.InvariantCulture));
            sb.AppendLine("CaptureY=" + CaptureY.ToString(CultureInfo.InvariantCulture));
            sb.AppendLine("CaptureWidth=" + CaptureWidth.ToString(CultureInfo.InvariantCulture));
            sb.AppendLine("CaptureHeight=" + CaptureHeight.ToString(CultureInfo.InvariantCulture));
            sb.AppendLine("TintOpacity=" + TintOpacity.ToString(CultureInfo.InvariantCulture));
            sb.AppendLine("GhostEnabled=" + GhostEnabled.ToString());
            sb.AppendLine("GhostHeight=" + GhostHeight.ToString(CultureInfo.InvariantCulture));
            sb.AppendLine("SoundEnabled=" + SoundEnabled.ToString());
            sb.AppendLine("ArrowMoveEnabled=" + ArrowMoveEnabled.ToString());
            sb.AppendLine("UseDotDateFormat=" + UseDotDateFormat.ToString());
            sb.AppendLine("CaptureHotkeyModifiers=" + CaptureHotkeyModifiers.ToString(CultureInfo.InvariantCulture));
            sb.AppendLine("CaptureHotkeyKey=" + CaptureHotkeyKey.ToString());
            sb.AppendLine("UndoHotkeyModifiers=" + UndoHotkeyModifiers.ToString(CultureInfo.InvariantCulture));
            sb.AppendLine("UndoHotkeyKey=" + UndoHotkeyKey.ToString());

            string dir = Path.GetDirectoryName(path);
            if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
            {
                Directory.CreateDirectory(dir);
            }

            File.WriteAllText(path, sb.ToString(), Encoding.UTF8);
        }

        public static Rectangle ClampRectToVirtualScreen(Rectangle rect)
        {
            return ClampRectToBounds(rect, SystemInformation.VirtualScreen);
        }

        public static Rectangle ClampRectToBounds(Rectangle rect, Rectangle bounds)
        {
            int w = Math.Max(MinCaptureWidth, Math.Min(rect.Width, Math.Max(MinCaptureWidth, bounds.Width - 20)));
            int h = Math.Max(MinCaptureHeight, Math.Min(rect.Height, Math.Max(MinCaptureHeight, bounds.Height - 100)));
            int x = rect.X;
            int y = rect.Y;

            // Keep enough margin so the frame and control bar are reachable
            int minX = bounds.Left;
            int maxX = Math.Max(minX, bounds.Right - w);
            int minY = bounds.Top + 76;
            int maxY = Math.Max(minY, bounds.Bottom - h);

            if (x < minX) x = minX;
            if (x > maxX) x = maxX;
            if (y < minY) y = minY;
            if (y > maxY) y = maxY;

            return new Rectangle(x, y, w, h);
        }

        public static string FormatHotkey(uint modifiers, Keys key)
        {
            if (key == Keys.None)
            {
                return "None";
            }

            List<string> parts = new List<string>();
            if ((modifiers & NativeMethods.MOD_CONTROL) != 0) parts.Add("Ctrl");
            if ((modifiers & NativeMethods.MOD_ALT) != 0) parts.Add("Alt");
            if ((modifiers & NativeMethods.MOD_SHIFT) != 0) parts.Add("Shift");
            if ((modifiers & NativeMethods.MOD_WIN) != 0) parts.Add("Win");
            parts.Add(FormatKeyName(key));
            return string.Join("+", parts.ToArray());
        }

        private static string FormatKeyName(Keys key)
        {
            switch (key)
            {
                case Keys.PrintScreen: return "PrtSc";
                case Keys.Next: return "PgDn";
                case Keys.PageUp: return "PgUp";
                case Keys.Back: return "Backspace";
                case Keys.Oemtilde: return "~";
                case Keys.OemMinus: return "-";
                case Keys.Oemplus: return "=";
                default: return key.ToString();
            }
        }

        private static bool TryParseKey(string val, out Keys key)
        {
            key = Keys.None;
            if (string.IsNullOrEmpty(val))
            {
                return false;
            }
            try
            {
                object parsed = Enum.Parse(typeof(Keys), val, true);
                if (parsed is Keys)
                {
                    key = (Keys)parsed;
                    return true;
                }
            }
            catch
            {
            }
            return false;
        }

        private static int Clamp(int value, int min, int max)
        {
            if (value < min) return min;
            if (value > max) return max;
            return value;
        }
    }
}
