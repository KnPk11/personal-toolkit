using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Media;
using System.Text.RegularExpressions;

namespace SnapFrame
{
    internal sealed class CaptureTarget
    {
        public string FilePath { get; private set; }
        public string FileName { get; private set; }
        public int Number { get; private set; }

        public CaptureTarget(string filePath, string fileName, int number)
        {
            FilePath = filePath;
            FileName = fileName;
            Number = number;
        }
    }

    internal sealed class UndoRecord : IDisposable
    {
        public string FilePath { get; private set; }
        public Bitmap PreviousGhostStrip { get; private set; }

        public UndoRecord(string filePath, Bitmap previousGhostStrip)
        {
            FilePath = filePath;
            PreviousGhostStrip = previousGhostStrip;
        }

        public Bitmap TakeGhostStrip()
        {
            Bitmap bmp = PreviousGhostStrip;
            PreviousGhostStrip = null;
            return bmp;
        }

        public void Dispose()
        {
            if (PreviousGhostStrip != null)
            {
                PreviousGhostStrip.Dispose();
                PreviousGhostStrip = null;
            }
        }
    }

    internal sealed class UndoHistory : IDisposable
    {
        private const int MaxEntries = 30;
        private readonly List<UndoRecord> _items = new List<UndoRecord>();

        public int Count
        {
            get { return _items.Count; }
        }

        public void Push(string filePath, Bitmap previousGhostStrip)
        {
            _items.Add(new UndoRecord(filePath, previousGhostStrip));
            while (_items.Count > MaxEntries)
            {
                UndoRecord oldest = _items[0];
                _items.RemoveAt(0);
                oldest.Dispose();
            }
        }

        public UndoRecord Pop()
        {
            if (_items.Count == 0)
            {
                return null;
            }
            int lastIndex = _items.Count - 1;
            UndoRecord rec = _items[lastIndex];
            _items.RemoveAt(lastIndex);
            return rec;
        }

        public void Dispose()
        {
            for (int i = 0; i < _items.Count; i++)
            {
                _items[i].Dispose();
            }
            _items.Clear();
        }
    }

    internal static class CaptureEngine
    {
        private static readonly object _soundLock = new object();
        private static byte[] _clickWavBytes;

        public static string SanitizeDatePrefix(string raw)
        {
            return SanitizeDatePrefix(raw, false);
        }

        public static string SanitizeDatePrefix(string raw, bool useDots)
        {
            string fallbackFmt = useDots ? "yyyy.MM.dd" : "yyyy-MM-dd";
            string trimmed = raw == null ? "" : raw.Trim();
            if (trimmed.Length == 0)
            {
                return DateTime.Today.ToString(fallbackFmt);
            }

            char[] invalid = Path.GetInvalidFileNameChars();
            char[] chars = trimmed.ToCharArray();
            for (int i = 0; i < chars.Length; i++)
            {
                if (Array.IndexOf(invalid, chars[i]) >= 0)
                {
                    chars[i] = '-';
                }
            }

            string result = new string(chars).Trim().TrimEnd('.');
            if (result.Length == 0)
            {
                return DateTime.Today.ToString(fallbackFmt);
            }

            return result;
        }

        public static string ConvertDateFormat(string text, bool useDots)
        {
            string sep = useDots ? "." : "-";
            string trimmed = text == null ? "" : text.Trim();
            if (trimmed.Length == 0)
            {
                return DateTime.Today.ToString(useDots ? "yyyy.MM.dd" : "yyyy-MM-dd");
            }

            Match m = Regex.Match(trimmed, @"^(\d{4})[-.](\d{2})[-.](\d{2})(.*)$");
            if (m.Success)
            {
                return m.Groups[1].Value + sep + m.Groups[2].Value + sep + m.Groups[3].Value + m.Groups[4].Value;
            }

            return trimmed;
        }

        public static int GetNextNumber(string folder, string datePrefix)
        {
            if (string.IsNullOrEmpty(folder) || !Directory.Exists(folder))
            {
                return 1;
            }

            string prefix = SanitizeDatePrefix(datePrefix);
            string pattern = "^" + Regex.Escape(prefix) + @" - (\d+)\.png$";
            Regex regex = new Regex(pattern, RegexOptions.IgnoreCase);

            int maxNum = 0;
            try
            {
                string[] files = Directory.GetFiles(folder, "*.png", SearchOption.TopDirectoryOnly);
                for (int i = 0; i < files.Length; i++)
                {
                    string name = Path.GetFileName(files[i]);
                    Match m = regex.Match(name);
                    if (m.Success)
                    {
                        int n;
                        if (int.TryParse(m.Groups[1].Value, out n) && n > maxNum)
                        {
                            maxNum = n;
                        }
                    }
                }
            }
            catch
            {
                return 1;
            }

            return maxNum + 1;
        }

        public static string BuildFileName(string datePrefix, int number)
        {
            string prefix = SanitizeDatePrefix(datePrefix);
            return string.Format("{0} - {1:D3}.png", prefix, number);
        }

        public static CaptureTarget GetNextFilePath(string folder, string datePrefix)
        {
            if (!Directory.Exists(folder))
            {
                Directory.CreateDirectory(folder);
            }

            string prefix = SanitizeDatePrefix(datePrefix);
            int num = GetNextNumber(folder, prefix);
            string fileName = BuildFileName(prefix, num);
            string fullPath = Path.Combine(folder, fileName);

            while (File.Exists(fullPath))
            {
                num++;
                fileName = BuildFileName(prefix, num);
                fullPath = Path.Combine(folder, fileName);
            }

            return new CaptureTarget(fullPath, fileName, num);
        }

        public static Bitmap CaptureRegion(Rectangle rect)
        {
            if (rect.Width <= 0 || rect.Height <= 0)
            {
                throw new ArgumentException("Capture region dimensions must be positive.");
            }

            Bitmap bmp = new Bitmap(rect.Width, rect.Height, PixelFormat.Format32bppArgb);
            using (Graphics g = Graphics.FromImage(bmp))
            {
                g.CopyFromScreen(rect.X, rect.Y, 0, 0, rect.Size, CopyPixelOperation.SourceCopy);
            }
            return bmp;
        }

        public static Bitmap ExtractBottomStrip(Bitmap source, int stripHeight)
        {
            if (source == null || stripHeight <= 0)
            {
                return null;
            }

            int h = Math.Min(stripHeight, source.Height);
            Rectangle srcRect = new Rectangle(0, source.Height - h, source.Width, h);
            return source.Clone(srcRect, PixelFormat.Format32bppArgb);
        }

        public static Bitmap CloneBitmap(Bitmap source)
        {
            if (source == null)
            {
                return null;
            }
            return source.Clone(new Rectangle(0, 0, source.Width, source.Height), source.PixelFormat);
        }

        public static byte[] BuildClickWavBytes()
        {
            const int sampleRate = 22050;
            const int durationMs = 35;
            int numSamples = (sampleRate * durationMs) / 1000;
            int dataBytes = numSamples * 2;

            using (MemoryStream ms = new MemoryStream(44 + dataBytes))
            using (BinaryWriter bw = new BinaryWriter(ms))
            {
                // RIFF header
                bw.Write(new char[] { 'R', 'I', 'F', 'F' });
                bw.Write(36 + dataBytes);
                bw.Write(new char[] { 'W', 'A', 'V', 'E' });

                // fmt chunk
                bw.Write(new char[] { 'f', 'm', 't', ' ' });
                bw.Write(16);
                bw.Write((short)1); // PCM
                bw.Write((short)1); // Mono
                bw.Write(sampleRate);
                bw.Write(sampleRate * 2); // byte rate
                bw.Write((short)2); // block align
                bw.Write((short)16); // bits per sample

                // data chunk
                bw.Write(new char[] { 'd', 'a', 't', 'a' });
                bw.Write(dataBytes);

                Random rng = new Random(42);
                for (int i = 0; i < numSamples; i++)
                {
                    double t = (double)i / sampleRate;
                    double env = Math.Exp(-t * 140.0);
                    double tone = Math.Sin(2.0 * Math.PI * 1400.0 * t) * 0.55;
                    double click = Math.Sin(2.0 * Math.PI * 3200.0 * t) * Math.Exp(-t * 380.0) * 0.35;
                    double noise = (rng.NextDouble() * 2.0 - 1.0) * Math.Exp(-t * 420.0) * 0.25;
                    double sample = (tone + click + noise) * env * 0.42;
                    if (sample > 1.0) sample = 1.0;
                    if (sample < -1.0) sample = -1.0;
                    bw.Write((short)(sample * 32767.0));
                }

                bw.Flush();
                return ms.ToArray();
            }
        }

        public static void PlayShutterClick()
        {
            try
            {
                byte[] wav;
                lock (_soundLock)
                {
                    if (_clickWavBytes == null)
                    {
                        _clickWavBytes = BuildClickWavBytes();
                    }
                    wav = _clickWavBytes;
                }

                MemoryStream ms = new MemoryStream(wav);
                SoundPlayer player = new SoundPlayer(ms);
                player.Play();
            }
            catch
            {
                // Ignore audio playback errors
            }
        }
    }
}
