// SnapFrame (v1.0) — Per-Monitor DPI v2 click-through screenshot overlay for chat/DM archival.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Text;
using System.Windows.Forms;

namespace SnapFrame
{
    internal static class Program
    {
        internal const string AppVersion = "1.0.0";

        [STAThread]
        private static int Main(string[] args)
        {
            string dpiMode = NativeMethods.EnablePerMonitorDpiV2();

            if (args != null && args.Length > 0 && string.Equals(args[0], "--selftest", StringComparison.OrdinalIgnoreCase))
            {
                string logPath = args.Length > 1 ? args[1] : null;
                return RunSelfTest(dpiMode, logPath);
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new ControlBarForm());
            return 0;
        }

        private static int RunSelfTest(string dpiMode, string logPath)
        {
            List<string> lines = new List<string>();
            int passed = 0;
            int failed = 0;
            string tempRoot = Path.Combine(Path.GetTempPath(), "SnapFrame_SelfTest_" + Guid.NewGuid().ToString("N"));

            try
            {
                Directory.CreateDirectory(tempRoot);

                // 1. DPI awareness initialization check
                AssertTest("DPI init", !string.IsNullOrEmpty(dpiMode), "mode=" + dpiMode, lines, ref passed, ref failed);

                // 1b. App version metadata
                AssertTest("App version metadata", AppVersion == "1.0.0", "version=" + AppVersion, lines, ref passed, ref failed);

                // 2. Date sanitization
                string san1 = CaptureEngine.SanitizeDatePrefix("  2024-03-19  ");
                AssertTest("Sanitize trim", san1 == "2024-03-19", "got=" + san1, lines, ref passed, ref failed);

                string san2 = CaptureEngine.SanitizeDatePrefix("2024/03:19*?");
                AssertTest("Sanitize invalid chars", san2.IndexOfAny(Path.GetInvalidFileNameChars()) < 0 && san2 == "2024-03-19--", "got=" + san2, lines, ref passed, ref failed);

                // 3. Auto-numbering starts at 001
                CaptureTarget t1 = CaptureEngine.GetNextFilePath(tempRoot, "2024-03-19");
                AssertTest("First file name", t1.FileName == "2024-03-19 - 001.png" && t1.Number == 1, "got=" + t1.FileName, lines, ref passed, ref failed);
                File.WriteAllBytes(t1.FilePath, new byte[] { 1, 2, 3 });

                // 4. Increments to 002
                CaptureTarget t2 = CaptureEngine.GetNextFilePath(tempRoot, "2024-03-19");
                AssertTest("Increment to 002", t2.FileName == "2024-03-19 - 002.png" && t2.Number == 2, "got=" + t2.FileName, lines, ref passed, ref failed);
                File.WriteAllBytes(t2.FilePath, new byte[] { 1, 2, 3 });

                // 5. Handles gaps cleanly (max + 1)
                string gapFile = Path.Combine(tempRoot, "2024-03-19 - 010.png");
                File.WriteAllBytes(gapFile, new byte[] { 1, 2, 3 });
                CaptureTarget t3 = CaptureEngine.GetNextFilePath(tempRoot, "2024-03-19");
                AssertTest("Max+1 after gap", t3.FileName == "2024-03-19 - 011.png" && t3.Number == 11, "got=" + t3.FileName, lines, ref passed, ref failed);

                // 6. Resets to 001 on different date
                CaptureTarget t4 = CaptureEngine.GetNextFilePath(tempRoot, "2024-03-20");
                AssertTest("Reset on new date", t4.FileName == "2024-03-20 - 001.png" && t4.Number == 1, "got=" + t4.FileName, lines, ref passed, ref failed);

                // 7. Ignores unrelated PNG files
                File.WriteAllBytes(Path.Combine(tempRoot, "random screenshot.png"), new byte[] { 1, 2, 3 });
                int nOther = CaptureEngine.GetNextNumber(tempRoot, "2024-03-20");
                AssertTest("Ignore unrelated PNG", nOther == 1, "got=" + nOther, lines, ref passed, ref failed);

                // 8. Settings INI round-trip
                string iniPath = Path.Combine(tempRoot, "settings.ini");
                AppSettings s = new AppSettings();
                s.SaveFolder = tempRoot;
                s.CaptureX = 120;
                s.CaptureY = 140;
                s.CaptureWidth = 640;
                s.CaptureHeight = 480;
                s.TintOpacity = 18;
                s.GhostEnabled = false;
                s.GhostHeight = 44;
                s.SoundEnabled = false;
                s.ArrowMoveEnabled = true;
                s.UseDotDateFormat = true;
                s.CaptureHotkeyModifiers = NativeMethods.MOD_ALT;
                s.CaptureHotkeyKey = Keys.F10;
                s.UndoHotkeyModifiers = NativeMethods.MOD_CONTROL | NativeMethods.MOD_SHIFT;
                s.UndoHotkeyKey = Keys.Z;
                s.SaveTo(iniPath);

                AppSettings loaded = AppSettings.LoadFrom(iniPath);
                bool roundTripOk = loaded.SaveFolder == tempRoot
                    && loaded.TintOpacity == 18
                    && loaded.GhostEnabled == false
                    && loaded.GhostHeight == 44
                    && loaded.SoundEnabled == false
                    && loaded.ArrowMoveEnabled == true
                    && loaded.UseDotDateFormat == true
                    && loaded.CaptureHotkeyModifiers == NativeMethods.MOD_ALT
                    && loaded.CaptureHotkeyKey == Keys.F10
                    && loaded.UndoHotkeyKey == Keys.Z;
                AssertTest("Settings INI round-trip", roundTripOk,
                    "tint=" + loaded.TintOpacity + ",hk=" + AppSettings.FormatHotkey(loaded.CaptureHotkeyModifiers, loaded.CaptureHotkeyKey),
                    lines, ref passed, ref failed);

                // 9. Clamp off-screen rect
                Rectangle bounds = new Rectangle(0, 0, 1920, 1080);
                Rectangle clamped = AppSettings.ClampRectToBounds(new Rectangle(-500, -300, 700, 600), bounds);
                bool clampOk = clamped.X == 0 && clamped.Y >= 76 && clamped.Right <= 1920 && clamped.Bottom <= 1080;
                AssertTest("Clamp off-screen rect", clampOk, clamped.ToString(), lines, ref passed, ref failed);

                // 10. Synthesized shutter click WAV validation
                byte[] wav = CaptureEngine.BuildClickWavBytes();
                bool wavOk = wav.Length > 44
                    && wav[0] == (byte)'R' && wav[1] == (byte)'I' && wav[2] == (byte)'F' && wav[3] == (byte)'F'
                    && wav[8] == (byte)'W' && wav[9] == (byte)'A' && wav[10] == (byte)'V' && wav[11] == (byte)'E';
                AssertTest("Shutter WAV header", wavOk, "bytes=" + wav.Length, lines, ref passed, ref failed);

                // 11. Undo delete/recycle bin + Ghost strip extraction
                using (Bitmap dummy = new Bitmap(100, 80))
                {
                    using (Bitmap strip = CaptureEngine.ExtractBottomStrip(dummy, 36))
                    {
                        AssertTest("Ghost strip extract", strip != null && strip.Width == 100 && strip.Height == 36,
                            strip == null ? "null" : (strip.Width + "x" + strip.Height), lines, ref passed, ref failed);
                    }
                }

                string undoFile = Path.Combine(tempRoot, "undo_test.png");
                File.WriteAllBytes(undoFile, new byte[] { 9, 8, 7 });
                bool undoDeleted = NativeMethods.SendToRecycleBin(undoFile);
                AssertTest("Undo delete file", undoDeleted && !File.Exists(undoFile), "deleted=" + undoDeleted, lines, ref passed, ref failed);

                // 12. Hotkey formatting
                string fmt = AppSettings.FormatHotkey(NativeMethods.MOD_CONTROL | NativeMethods.MOD_SHIFT, Keys.F9);
                AssertTest("Format hotkey", fmt == "Ctrl+Shift+F9", "got=" + fmt, lines, ref passed, ref failed);

                // 13. DPI scale lookup
                float dpiScale = NativeMethods.GetDpiScaleForPoint(new Point(0, 0));
                AssertTest("DPI scale lookup", dpiScale >= 1.0f, "scale=" + dpiScale.ToString("0.00"), lines, ref passed, ref failed);

                // 14. Default capture dimensions
                AppSettings defaults = new AppSettings();
                AssertTest("Default size 750x1050", defaults.CaptureWidth == 750 && defaults.CaptureHeight == 1050,
                    defaults.CaptureWidth + "x" + defaults.CaptureHeight, lines, ref passed, ref failed);

                // 15. Arrow-hold acceleration curve
                int s1 = ControlBarForm.ComputeHoldArrowStep(100);
                int s2 = ControlBarForm.ComputeHoldArrowStep(300);
                int s3 = ControlBarForm.ComputeHoldArrowStep(800);
                int s4 = ControlBarForm.ComputeHoldArrowStep(1500);
                AssertTest("Arrow hold acceleration", s1 == 0 && s2 == 2 && s3 == 6 && s4 == 14,
                    string.Format("{0},{1},{2},{3}", s1, s2, s3, s4), lines, ref passed, ref failed);

                // 16. Date format conversion
                string c1 = CaptureEngine.ConvertDateFormat("2026-12-24", true);
                string c2 = CaptureEngine.ConvertDateFormat("2026.12.24 - note", false);
                AssertTest("Convert date format", c1 == "2026.12.24" && c2 == "2026-12-24 - note",
                    c1 + " | " + c2, lines, ref passed, ref failed);

                // 17. Dot-delimited file numbering isolated from dash-delimited
                File.WriteAllBytes(Path.Combine(tempRoot, "2026.07.16 - 001.png"), new byte[] { 1, 2, 3 });
                File.WriteAllBytes(Path.Combine(tempRoot, "2026-07-16 - 009.png"), new byte[] { 1, 2, 3 });
                CaptureTarget td = CaptureEngine.GetNextFilePath(tempRoot, "2026.07.16");
                AssertTest("Dot-delimited numbering", td.FileName == "2026.07.16 - 002.png" && td.Number == 2,
                    "got=" + td.FileName, lines, ref passed, ref failed);

                // 18. Height button hold-to-repeat acceleration
                int h1 = ControlBarForm.ComputeHeightRepeatStep(100, 10);
                int h2 = ControlBarForm.ComputeHeightRepeatStep(400, 10);
                int h3 = ControlBarForm.ComputeHeightRepeatStep(1000, 10);
                int h4 = ControlBarForm.ComputeHeightRepeatStep(1000, -10);
                AssertTest("Height repeat acceleration", h1 == 0 && h2 == 10 && h3 == 20 && h4 == -20,
                    string.Format("{0},{1},{2},{3}", h1, h2, h3, h4), lines, ref passed, ref failed);
            }
            catch (Exception ex)
            {
                failed++;
                lines.Add("FAIL [Unhandled exception]: " + ex.ToString());
            }
            finally
            {
                try
                {
                    if (Directory.Exists(tempRoot))
                    {
                        Directory.Delete(tempRoot, true);
                    }
                }
                catch
                {
                }
            }

            lines.Add(string.Format("SUMMARY: {0} passed, {1} failed", passed, failed));
            string report = string.Join(Environment.NewLine, lines.ToArray()) + Environment.NewLine;

            if (!string.IsNullOrEmpty(logPath))
            {
                try
                {
                    File.WriteAllText(logPath, report, Encoding.UTF8);
                }
                catch
                {
                }
            }

            return failed == 0 ? 0 : 1;
        }

        private static void AssertTest(
            string name,
            bool condition,
            string detail,
            List<string> lines,
            ref int passed,
            ref int failed)
        {
            if (condition)
            {
                passed++;
                lines.Add(string.Format("PASS [{0}] ({1})", name, detail));
            }
            else
            {
                failed++;
                lines.Add(string.Format("FAIL [{0}] ({1})", name, detail));
            }
        }
    }
}
