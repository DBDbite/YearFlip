using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using Rectangle = System.Windows.Shapes.Rectangle;
using System.Windows.Threading;
using Microsoft.Win32;

namespace AnnualSummary;

public partial class MainWindow : Window
{
    private readonly List<string> _photos = new();
    private int _selected = -1;          // 选中的照片（同时是封面图）
    private string? _music;
    private double[] _peaks = Array.Empty<double>();
    private double _musicDur;
    private bool _waveDragging;
    private readonly MediaPlayer _player = new();
    private DispatcherTimer? _playTimer;
    private string _coverStyle = "flip";   // 封面固定开头翻页牌
    private string _introCard = "dark";
    private string _introParticles = "fireworks,stars";
    private string _introBg = "navy";
    private string _introCardAnim = "drop";
    private string _introTitleAnim = "stamp";
    private string _introYearAnim = "flip";
    private string _elementPath = "";
    private string _elementPos = "bottom-right";
    private double _elementSize = 0.22;
    private string _accent = "gold";
    private string _aspect = "horizontal";
    private string _beatMode = "auto";
    private int _beatsPerPhoto = 2;
    private int _lastYear;
    private double _targetDuration;
    private string _photoMotion = "fade";
    private bool _cropWatermark = false;
    private bool _generating;
    private CancellationTokenSource? _cancel;
    private string? _lastOutput;

    private static readonly string[] ImgExts =
        { ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff" };

    private string BaseDir => AppContext.BaseDirectory;
    private string OutDir => Path.Combine(BaseDir, "输出");

    public MainWindow()
    {
        InitializeComponent();
        BuildAccentDots();
        int thisYear = DateTime.Now.Year;
        YearBox.Text = thisYear.ToString();
        _lastYear = thisYear;
        CreditsBox.Text = string.Join("\n",
            $"谢谢你，{thisYear}", "", "所有的相遇、努力、遗憾", "都值得被记住", "",
            "新的一年", "继续向前", "", $"HELLO {thisYear + 1}");
        YearBox.TextChanged += (_, _) =>
        {
            if (int.TryParse(YearBox.Text.Trim(), out int y) && y != _lastYear)
            {
                CreditsBox.Text = CreditsBox.Text
                    .Replace($"HELLO {_lastYear + 1}", $"HELLO {y + 1}")
                    .Replace($"谢谢你，{_lastYear}", $"谢谢你，{y}");
                _lastYear = y;
            }
        };
        Loaded += (_, _) => PlayEntrance();
    }

    // ---------- 入场动画 ----------
    private void PlayEntrance()
    {
        int i = 0;
        foreach (UIElement card in SettingsPanel.Children)
        {
            card.Opacity = 0;
            var slide = new TranslateTransform(0, 26);
            card.RenderTransform = slide;
            var fade = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(520))
            { BeginTime = TimeSpan.FromMilliseconds(90 * i), EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut } };
            var move = new DoubleAnimation(26, 0, TimeSpan.FromMilliseconds(520))
            { BeginTime = TimeSpan.FromMilliseconds(90 * i), EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut } };
            card.BeginAnimation(OpacityProperty, fade);
            slide.BeginAnimation(TranslateTransform.YProperty, move);
            i++;
        }
    }

    private void ShowToast(string text)
    {
        ToastText.Text = text;
        var show = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(220));
        var hide = new DoubleAnimation(1, 0, TimeSpan.FromMilliseconds(450))
        { BeginTime = TimeSpan.FromMilliseconds(2400) };
        var sb = new Storyboard();
        Storyboard.SetTarget(show, Toast);
        Storyboard.SetTargetProperty(show, new PropertyPath(OpacityProperty));
        Storyboard.SetTarget(hide, Toast);
        Storyboard.SetTargetProperty(hide, new PropertyPath(OpacityProperty));
        sb.Children.Add(show);
        sb.Children.Add(hide);
        sb.Begin();
    }

    // ---------- 窗口 ----------
    private void TitleBar_Drag(object sender, MouseButtonEventArgs e)
    {
        if (e.ClickCount == 2)
            WindowState = WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized;
        else
            DragMove();
    }

    private void BtnMin_Click(object sender, RoutedEventArgs e) => WindowState = WindowState.Minimized;
    private void BtnClose_Click(object sender, RoutedEventArgs e) => Close();

    // ---------- 照片 ----------
    private void Window_DragOver(object sender, DragEventArgs e)
    {
        e.Effects = e.Data.GetDataPresent(DataFormats.FileDrop)
            ? DragDropEffects.Copy : DragDropEffects.None;
        e.Handled = true;
    }

    private void Window_Drop(object sender, DragEventArgs e)
    {
        if (e.Data.GetData(DataFormats.FileDrop) is string[] files)
            AddPaths(files);
    }

    private void DropZone_Click(object sender, MouseButtonEventArgs e) => PickPhotos();
    private void AddPhotos_Click(object sender, RoutedEventArgs e) => PickPhotos();

    private void PickPhotos()
    {
        var dlg = new OpenFileDialog
        {
            Multiselect = true,
            Title = "选择照片",
            Filter = "照片|*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.gif|所有文件|*.*",
        };
        if (dlg.ShowDialog() == true) AddPaths(dlg.FileNames);
    }

    private void AddPaths(IEnumerable<string> paths)
    {
        int added = 0;
        foreach (string p in paths)
        {
            if (Directory.Exists(p))
            {
                foreach (string f in Directory.EnumerateFiles(p).OrderBy(x => x))
                    if (IsImage(f) && !_photos.Contains(f)) { _photos.Add(f); added++; }
            }
            else if (IsImage(p) && !_photos.Contains(p)) { _photos.Add(p); added++; }
            else if (IsAudio(p)) { SetMusic(p); }
        }
        if (added > 0)
        {
            RebuildThumbs(animateFrom: _photos.Count - added);
            ShowToast($"已添加 {added} 张照片");
        }
    }

    private static bool IsImage(string p) =>
        ImgExts.Contains(Path.GetExtension(p).ToLowerInvariant());

    private static bool IsAudio(string p) =>
        new[] { ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg" }
            .Contains(Path.GetExtension(p).ToLowerInvariant());

    private void RebuildThumbs(int animateFrom = int.MaxValue)
    {
        ThumbPanel.Children.Clear();
        bool has = _photos.Count > 0;
        DropZone.Visibility = has ? Visibility.Collapsed : Visibility.Visible;
        ThumbScroll.Visibility = has ? Visibility.Visible : Visibility.Collapsed;
        PhotoCount.Text = has ? $"共 {_photos.Count} 张 · 点选封面 · 拖动排序" : "还没有照片";

        for (int i = 0; i < _photos.Count; i++)
        {
            int idx = i;
            var img = new Image { Stretch = Stretch.UniformToFill, Source = LoadThumb(_photos[i]) };
            RenderOptions.SetBitmapScalingMode(img, BitmapScalingMode.LowQuality);
            var frame = new Border
            {
                Width = 94, Height = 94, Margin = new Thickness(5),
                CornerRadius = new CornerRadius(12), ClipToBounds = true,
                BorderThickness = new Thickness(i == _selected ? 2.5 : 1),
                BorderBrush = i == _selected
                    ? (Brush)FindResource("GoldBrush")
                    : (Brush)FindResource("LineBrush"),
                Cursor = Cursors.Hand,
                RenderTransformOrigin = new Point(0.5, 0.5),
                ToolTip = Path.GetFileName(_photos[i]),
                Tag = _photos[i],
            };
            var grid = new Grid();
            grid.Children.Add(img);
            var badge = new Border
            {
                Background = new SolidColorBrush(Color.FromArgb(190, 12, 15, 30)),
                CornerRadius = new CornerRadius(8),
                HorizontalAlignment = HorizontalAlignment.Left,
                VerticalAlignment = VerticalAlignment.Bottom,
                Margin = new Thickness(5), Padding = new Thickness(7, 2, 7, 2),
                Child = new TextBlock
                {
                    Text = (i + 1).ToString(), FontSize = 11,
                    Foreground = Brushes.White,
                },
            };
            grid.Children.Add(badge);
            if (i == _selected)
            {
                grid.Children.Add(new Border
                {
                    Background = (Brush)FindResource("GoldBrush"),
                    CornerRadius = new CornerRadius(8),
                    HorizontalAlignment = HorizontalAlignment.Left,
                    VerticalAlignment = VerticalAlignment.Top,
                    Margin = new Thickness(5), Padding = new Thickness(7, 2, 7, 2),
                    Child = new TextBlock
                    {
                        Text = "封面", FontSize = 11, FontWeight = FontWeights.Bold,
                        Foreground = new SolidColorBrush(Color.FromRgb(0x23, 0x1A, 0x04)),
                    },
                });
            }
            var del = new Button
            {
                Content = "✕", Width = 24, Height = 24, FontSize = 11,
                HorizontalAlignment = HorizontalAlignment.Right,
                VerticalAlignment = VerticalAlignment.Top,
                Margin = new Thickness(4), Opacity = 0,
                Style = (Style)FindResource("GhostButton"),
            };
            del.Click += (_, _) =>
            {
                _photos.RemoveAt(idx);
                if (_selected >= _photos.Count) _selected = _photos.Count - 1;
                RebuildThumbs();
            };
            grid.Children.Add(del);
            frame.Child = grid;
            frame.MouseEnter += (_, _) =>
            {
                del.BeginAnimation(OpacityProperty,
                    new DoubleAnimation(1, TimeSpan.FromMilliseconds(150)));
                AnimateScale(frame, 1.045);
            };
            frame.MouseLeave += (_, _) =>
            {
                del.BeginAnimation(OpacityProperty,
                    new DoubleAnimation(0, TimeSpan.FromMilliseconds(150)));
                AnimateScale(frame, 1.0);
            };
            frame.MouseLeftButtonUp += (_, _) =>
            {
                _selected = idx;
                RebuildThumbs();
            };
            // 拖动排序：按住拖到目标照片上松手
            frame.AllowDrop = true;
            Point dragStart = default;
            frame.PreviewMouseLeftButtonDown += (_, e) =>
                dragStart = e.GetPosition(frame);
            frame.PreviewMouseMove += (_, e) =>
            {
                if (e.LeftButton != MouseButtonState.Pressed) return;
                Point pos = e.GetPosition(frame);
                if (Math.Abs(pos.X - dragStart.X) < 8 &&
                    Math.Abs(pos.Y - dragStart.Y) < 8) return;
                frame.Opacity = 0.55;
                DragDrop.DoDragDrop(frame, idx, DragDropEffects.Move);
                frame.Opacity = 1;
            };
            frame.DragOver += (_, e) =>
            {
                e.Effects = e.Data.GetDataPresent(typeof(int))
                    ? DragDropEffects.Move : DragDropEffects.None;
                if (e.Effects == DragDropEffects.Move)
                {
                    frame.BorderBrush = (Brush)FindResource("GoldBrush");
                    AnimateScale(frame, 1.07);
                }
                e.Handled = true;
            };
            frame.DragLeave += (_, _) =>
            {
                frame.BorderBrush = idx == _selected
                    ? (Brush)FindResource("GoldBrush")
                    : (Brush)FindResource("LineBrush");
                AnimateScale(frame, 1.0);
            };
            frame.Drop += (_, e) =>
            {
                if (e.Data.GetData(typeof(int)) is int from && from != idx)
                {
                    // FLIP 动画：记下旧位置，重排后从旧位置滑到新位置
                    var oldPos = new Dictionary<string, Point>();
                    foreach (FrameworkElement child in ThumbPanel.Children)
                        if (child.Tag is string tag)
                            oldPos[tag] = child.TranslatePoint(new Point(0, 0), ThumbPanel);
                    string moved = _photos[from];
                    _photos.RemoveAt(from);
                    _photos.Insert(idx, moved);
                    _selected = idx;
                    RebuildThumbs();
                    ThumbPanel.UpdateLayout();
                    foreach (FrameworkElement child in ThumbPanel.Children)
                    {
                        if (child.Tag is not string tag ||
                            !oldPos.TryGetValue(tag, out Point before)) continue;
                        Point now = child.TranslatePoint(new Point(0, 0), ThumbPanel);
                        double dx = before.X - now.X, dy = before.Y - now.Y;
                        if (Math.Abs(dx) < 1 && Math.Abs(dy) < 1) continue;
                        var slide = new TranslateTransform(dx, dy);
                        child.RenderTransform = slide;
                        var ease = new CubicEase { EasingMode = EasingMode.EaseOut };
                        slide.BeginAnimation(TranslateTransform.XProperty,
                            new DoubleAnimation(dx, 0, TimeSpan.FromMilliseconds(300))
                            { EasingFunction = ease });
                        slide.BeginAnimation(TranslateTransform.YProperty,
                            new DoubleAnimation(dy, 0, TimeSpan.FromMilliseconds(300))
                            { EasingFunction = ease });
                    }
                    ShowToast($"已移到第 {idx + 1} 张");
                }
                e.Handled = true;
            };
            ThumbPanel.Children.Add(frame);

            if (i >= animateFrom)
            {
                frame.Opacity = 0;
                var st = new ScaleTransform(0.7, 0.7);
                frame.RenderTransform = st;
                int delay = (i - animateFrom) * 45;
                var ease = new BackEase { EasingMode = EasingMode.EaseOut, Amplitude = 0.5 };
                frame.BeginAnimation(OpacityProperty, new DoubleAnimation(0, 1,
                    TimeSpan.FromMilliseconds(320)) { BeginTime = TimeSpan.FromMilliseconds(delay) });
                st.BeginAnimation(ScaleTransform.ScaleXProperty, new DoubleAnimation(0.7, 1,
                    TimeSpan.FromMilliseconds(380)) { BeginTime = TimeSpan.FromMilliseconds(delay), EasingFunction = ease });
                st.BeginAnimation(ScaleTransform.ScaleYProperty, new DoubleAnimation(0.7, 1,
                    TimeSpan.FromMilliseconds(380)) { BeginTime = TimeSpan.FromMilliseconds(delay), EasingFunction = ease });
            }
        }
    }

    private static void AnimateScale(FrameworkElement el, double to)
    {
        if (el.RenderTransform is not ScaleTransform st)
        {
            st = new ScaleTransform(1, 1);
            el.RenderTransform = st;
        }
        var anim = new DoubleAnimation(to, TimeSpan.FromMilliseconds(160))
        { EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut } };
        st.BeginAnimation(ScaleTransform.ScaleXProperty, anim);
        st.BeginAnimation(ScaleTransform.ScaleYProperty, anim.Clone());
    }

    private static readonly Dictionary<string, BitmapImage> _thumbCache = new();

    private static BitmapImage LoadThumb(string path)
    {
        if (_thumbCache.TryGetValue(path, out var cached)) return cached;
        var bmp = new BitmapImage();
        bmp.BeginInit();
        bmp.CacheOption = BitmapCacheOption.OnLoad;
        bmp.DecodePixelWidth = 240;
        bmp.UriSource = new Uri(path);
        bmp.EndInit();
        bmp.Freeze();
        _thumbCache[path] = bmp;
        return bmp;
    }

    private async void SmartSort_Click(object sender, RoutedEventArgs e)
    {
        if (_photos.Count < 2) { ShowToast("照片太少，不用排"); return; }
        BtnSmartSort.IsEnabled = false;
        BtnSmartSort.Content = "排序中…";
        try
        {
            var sb = new StringBuilder();
            sb.Append($"\"{Engine.CorePath(BaseDir)}\"");
            foreach (string p in _photos) sb.Append($" \"{p}\"");
            sb.Append(" --smart-sort");
            var lines = new List<string>();
            int exit = await Engine.RunAsync(BaseDir, sb.ToString(),
                line => lines.Add(line), CancellationToken.None);
            string json = string.Join("", lines);
            var matches = Regex.Matches(json,
                "\"path\"\\s*:\\s*\"((?:\\\\.|[^\"\\\\])*)\"\\s*,\\s*\"label\"\\s*:\\s*\"([^\"]*)\"");
            if (exit != 0 || matches.Count != _photos.Count)
            {
                ShowToast("智能排序失败");
                return;
            }
            var sorted = new List<string>();
            var counts = new Dictionary<string, int>();
            foreach (Match m in matches)
            {
                sorted.Add(Regex.Unescape(m.Groups[1].Value));
                string label = m.Groups[2].Value;
                counts[label] = counts.GetValueOrDefault(label) + 1;
            }
            string? cover = _selected >= 0 ? _photos[_selected] : null;
            _photos.Clear();
            _photos.AddRange(sorted);
            _selected = cover != null ? _photos.IndexOf(cover) : -1;
            RebuildThumbs(animateFrom: 0);
            ShowToast("已按类型排序：" + string.Join(" · ",
                counts.Select(kv => $"{kv.Key} {kv.Value}")));
        }
        catch (Exception ex)
        {
            ShowToast("智能排序失败：" + ex.Message);
        }
        finally
        {
            BtnSmartSort.IsEnabled = true;
            BtnSmartSort.Content = "✨ 智能排序";
        }
    }

    private void ClearPhotos_Click(object sender, RoutedEventArgs e)
    {
        _photos.Clear();
        _selected = -1;
        RebuildThumbs();
    }

    private void IntroCard_Click(object sender, RoutedEventArgs e)
    {
        _introCard = sender == CardGold ? "gold" : sender == CardRed ? "red"
            : sender == CardGlass ? "glass" : "dark";
        SetChips((CardDark, _introCard == "dark"), (CardGold, _introCard == "gold"),
                 (CardRed, _introCard == "red"), (CardGlass, _introCard == "glass"));
    }

    private void IntroParticles_Click(object sender, RoutedEventArgs e)
    {
        var parts = new System.Collections.Generic.List<string>();
        if (PartFire.IsChecked == true) parts.Add("fireworks");
        if (PartStars.IsChecked == true) parts.Add("stars");
        if (PartSnow.IsChecked == true) parts.Add("snow");
        if (PartPetals.IsChecked == true) parts.Add("petals");
        if (PartGold.IsChecked == true) parts.Add("gold");
        _introParticles = parts.Count > 0 ? string.Join(",", parts) : "none";
    }
    private void IntroBg_Click(object sender, RoutedEventArgs e)
    {
        _introBg = sender == BgBlack ? "black" : sender == BgPurple ? "purple"
            : sender == BgWarm ? "warm" : sender == BgTeal ? "teal"
            : sender == BgAurora ? "aurora" : sender == BgPhoto ? "photo" : "navy";
        SetChips((BgNavy, _introBg == "navy"), (BgBlack, _introBg == "black"),
                 (BgPurple, _introBg == "purple"), (BgWarm, _introBg == "warm"),
                 (BgTeal, _introBg == "teal"), (BgAurora, _introBg == "aurora"),
                 (BgPhoto, _introBg == "photo"));
    }

    private void IntroCardAnim_Click(object sender, RoutedEventArgs e)
    {
        _introCardAnim = sender == AnimRise ? "rise" : sender == AnimFade ? "fade" : "drop";
        SetChips((AnimDrop, _introCardAnim == "drop"), (AnimRise, _introCardAnim == "rise"),
                 (AnimFade, _introCardAnim == "fade"));
    }

    private void IntroTitleAnim_Click(object sender, RoutedEventArgs e)
    {
        _introTitleAnim = sender == TitleFade ? "fade" : sender == TitleRise ? "rise" : "stamp";
        SetChips((TitleStamp, _introTitleAnim == "stamp"), (TitleFade, _introTitleAnim == "fade"),
                 (TitleRise, _introTitleAnim == "rise"));
    }

    private void IntroYearAnim_Click(object sender, RoutedEventArgs e)
    {
        _introYearAnim = sender == YearRoll ? "roll" : sender == YearFade ? "fade"
            : sender == YearZoom ? "zoom" : "flip";
        SetChips((YearFlip, _introYearAnim == "flip"), (YearRoll, _introYearAnim == "roll"),
                 (YearFade, _introYearAnim == "fade"), (YearZoom, _introYearAnim == "zoom"));
    }

    private void Element_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new Microsoft.Win32.OpenFileDialog
        {
            Title = "选择元素图片（贴纸/logo/照片）",
            Filter = "图片|*.png;*.jpg;*.jpeg;*.webp;*.bmp",
        };
        if (dlg.ShowDialog() == true)
        {
            _elementPath = dlg.FileName;
            ElementInfo.Text = "已加入：" + System.IO.Path.GetFileName(_elementPath);
            ShowToast("元素已加入，刷新预览看效果");
        }
    }

    private void ElementClear_Click(object sender, RoutedEventArgs e)
    {
        _elementPath = "";
        ElementInfo.Text = "可加透明底贴纸、logo、照片等素材，带上下浮动";
    }

    private void ElementPos_Click(object sender, RoutedEventArgs e)
    {
        _elementPos = sender == ElBL ? "bottom-left" : sender == ElTR ? "top-right"
            : sender == ElTL ? "top-left" : sender == ElCenter ? "center" : "bottom-right";
        SetChips((ElBR, _elementPos == "bottom-right"), (ElBL, _elementPos == "bottom-left"),
                 (ElTR, _elementPos == "top-right"), (ElTL, _elementPos == "top-left"),
                 (ElCenter, _elementPos == "center"));
    }

    private void ElementSize_Click(object sender, RoutedEventArgs e)
    {
        _elementSize = sender == ElSmall ? 0.13 : sender == ElBig ? 0.34 : 0.22;
        SetChips((ElSmall, _elementSize < 0.2), (ElMid, _elementSize == 0.22),
                 (ElBig, _elementSize > 0.3));
    }

    private void BuildAccentDots()
    {
        AccentPanel.Children.Clear();
        var accents = new[]
        {
            ("gold", "#E8B84B"), ("red", "#E5484D"), ("blue", "#4B9BE8"),
            ("green", "#3ECF8E"), ("pink", "#E86BA8"), ("white", "#F2EFE6"),
        };
        foreach (var (name, hex) in accents)
        {
            var dot = new Button
            {
                Width = 34, Height = 34, Margin = new Thickness(0, 0, 10, 8),
                Cursor = Cursors.Hand, Tag = name,
                RenderTransformOrigin = new Point(0.5, 0.5),
                Template = DotTemplate(hex, name == _accent),
            };
            dot.Click += (_, _) =>
            {
                _accent = name;
                BuildAccentDots();
                AnimateScale(dot, 1.15);
            };
            AccentPanel.Children.Add(dot);
        }
    }

    private static ControlTemplate DotTemplate(string hex, bool selected)
    {
        var color = (Color)ColorConverter.ConvertFromString(hex);
        var template = new ControlTemplate(typeof(Button));
        var border = new FrameworkElementFactory(typeof(Border));
        border.SetValue(Border.CornerRadiusProperty, new CornerRadius(17));
        border.SetValue(Border.BackgroundProperty, new SolidColorBrush(color));
        border.SetValue(Border.BorderThicknessProperty, new Thickness(selected ? 3 : 1));
        border.SetValue(Border.BorderBrushProperty,
            new SolidColorBrush(selected ? Colors.White : Color.FromRgb(0x2A, 0x31, 0x57)));
        template.VisualTree = border;
        return template;
    }

    private void SetChips(params (ToggleButton btn, bool on)[] chips)
    {
        foreach (var (btn, on) in chips) btn.IsChecked = on;
    }

    private void Aspect_Click(object sender, RoutedEventArgs e)
    {
        _aspect = sender == AspectHorizontal ? "horizontal" : "vertical";
        SetChips((AspectVertical, _aspect == "vertical"),
                 (AspectHorizontal, _aspect == "horizontal"));
    }

    private void BeatMode_Click(object sender, RoutedEventArgs e)
    {
        _beatMode = sender == BeatDrum ? "beat"
            : sender == BeatVocal ? "vocal"
            : sender == BeatUniform ? "uniform" : "auto";
        SetChips((BeatAuto, _beatMode == "auto"), (BeatDrum, _beatMode == "beat"),
                 (BeatVocal, _beatMode == "vocal"), (BeatUniform, _beatMode == "uniform"));
    }

    private void Beats_Click(object sender, RoutedEventArgs e)
    {
        _beatsPerPhoto = sender == Beats1 ? 1
            : sender == Beats3 ? 3
            : sender == Beats4 ? 4 : 2;
        SetChips((Beats1, _beatsPerPhoto == 1), (Beats2, _beatsPerPhoto == 2),
                 (Beats3, _beatsPerPhoto == 3), (Beats4, _beatsPerPhoto == 4));
    }

    private void Duration_Click(object sender, RoutedEventArgs e)
    {
        _targetDuration = sender == Dur15 ? 15
            : sender == Dur30 ? 30
            : sender == Dur45 ? 45
            : sender == Dur60 ? 60 : 0;
        SetChips((DurAuto, _targetDuration == 0), (Dur15, _targetDuration == 15),
                 (Dur30, _targetDuration == 30), (Dur45, _targetDuration == 45),
                 (Dur60, _targetDuration == 60));
    }

    private void Motion_Click(object sender, RoutedEventArgs e)
    {
        _photoMotion = sender == MotionZoom ? "zoom"
            : sender == MotionCut ? "cut" : "fade";
        SetChips((MotionFade, _photoMotion == "fade"),
                 (MotionZoom, _photoMotion == "zoom"),
                 (MotionCut, _photoMotion == "cut"));
    }

    private void CropWatermark_Click(object sender, RoutedEventArgs e)
    {
        _cropWatermark = CropWatermark.IsChecked == true;
        ShowToast(_cropWatermark ? "自动裁水印：开" : "自动裁水印：关");
    }

    // ---------- 音乐 ----------
    private void PickMusic_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Title = "选择音乐",
            Filter = "音乐|*.mp3;*.wav;*.m4a;*.aac;*.flac;*.ogg|所有文件|*.*",
        };
        if (dlg.ShowDialog() == true) SetMusic(dlg.FileName);
    }

    private void SetMusic(string path)
    {
        _music = path;
        MusicName.Text = "当前：" + Path.GetFileName(path) + "（生成时自动分析节拍）";
        ShowToast("已选音乐：" + Path.GetFileName(path));
        _ = LoadWaveformAsync(path);
    }

    private void ClearMusic_Click(object sender, RoutedEventArgs e)
    {
        _music = null;
        StopPreview();
        WaveBorder.Visibility = Visibility.Collapsed;
        MusicName.Text = "当前：内置原创 BGM（切图与节拍严格对齐）";
    }

    // ---------- 音轨波形 / 开始位置 / 试听 ----------
    private double MusicStart =>
        double.TryParse(MusicStartBox.Text.Trim(), out double v) && v > 0 ? v : 0;

    private async Task LoadWaveformAsync(string path)
    {
        WaveBorder.Visibility = Visibility.Visible;
        WaveInfo.Text = "正在生成音轨…";
        try
        {
            string baseDir = AppContext.BaseDirectory;
            string ffmpeg = new[]
            {
                Path.Combine(baseDir, "tools", "ffmpeg", "ffmpeg.exe"),
                Path.Combine(baseDir, "ffmpeg.exe"),
            }.FirstOrDefault(File.Exists) ?? "ffmpeg";
            var psi = new ProcessStartInfo(ffmpeg,
                $"-v error -i \"{path}\" -ac 1 -ar 8000 -f s16le -")
            {
                UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true,
            };
            using var proc = Process.Start(psi)!;
            using var ms = new MemoryStream();
            await proc.StandardOutput.BaseStream.CopyToAsync(ms);
            await proc.WaitForExitAsync();
            byte[] pcm = ms.ToArray();
            int samples = pcm.Length / 2;
            _musicDur = samples / 8000.0;
            const int buckets = 260;
            _peaks = new double[buckets];
            int per = Math.Max(1, samples / buckets);
            for (int b = 0; b < buckets; b++)
            {
                int peak = 0;
                for (int i = b * per; i < Math.Min(samples, (b + 1) * per); i += 4)
                {
                    int v = Math.Abs((short)(pcm[i * 2] | (pcm[i * 2 + 1] << 8)));
                    if (v > peak) peak = v;
                }
                _peaks[b] = peak / 32768.0;
            }
            WaveInfo.Text = $"总时长 {_musicDur:0.0} 秒 · 拖动金线选开始位置（当前 {MusicStart:0.0} 秒）";
            DrawWaveform();
        }
        catch (Exception ex)
        {
            WaveInfo.Text = "音轨生成失败：" + ex.Message;
        }
    }

    private void DrawWaveform(double playhead = -1)
    {
        WaveCanvas.Children.Clear();
        double w = WaveCanvas.ActualWidth, h = WaveCanvas.ActualHeight;
        if (w < 10 || _peaks.Length == 0) return;
        double bw = w / _peaks.Length;
        double startX = _musicDur > 0 ? MusicStart / _musicDur * w : 0;
        var gold = (Brush)FindResource("GoldBrush");
        var dim = new SolidColorBrush(Color.FromRgb(0x3A, 0x42, 0x66));
        for (int i = 0; i < _peaks.Length; i++)
        {
            double bh = Math.Max(2, _peaks[i] * (h - 14));
            var bar = new Rectangle
            {
                Width = Math.Max(1, bw - 1), Height = bh,
                RadiusX = 1, RadiusY = 1,
                Fill = i * bw < startX ? dim : gold,
            };
            Canvas.SetLeft(bar, i * bw);
            Canvas.SetTop(bar, (h - bh) / 2);
            WaveCanvas.Children.Add(bar);
        }
        var marker = new Rectangle { Width = 3, Height = h, Fill = Brushes.White };
        Canvas.SetLeft(marker, Math.Max(0, startX - 1));
        WaveCanvas.Children.Add(marker);
        var handle = new Border
        {
            Width = 16, Height = 16, CornerRadius = new CornerRadius(8),
            Background = gold, BorderBrush = Brushes.White, BorderThickness = new Thickness(2),
        };
        Canvas.SetLeft(handle, Math.Max(0, startX - 8));
        Canvas.SetTop(handle, 3);
        WaveCanvas.Children.Add(handle);
        if (playhead >= 0 && _musicDur > 0)
        {
            var head = new Rectangle
            {
                Width = 2, Height = h,
                Fill = new SolidColorBrush(Color.FromRgb(0xFF, 0x4D, 0x4F)),
            };
            Canvas.SetLeft(head, playhead / _musicDur * w);
            WaveCanvas.Children.Add(head);
        }
    }

    private void Wave_SizeChanged(object sender, SizeChangedEventArgs e) => DrawWaveform();

    private void WaveSeek(MouseEventArgs e)
    {
        if (_musicDur <= 0 || WaveCanvas.ActualWidth < 10) return;
        double ratio = Math.Clamp(e.GetPosition(WaveCanvas).X / WaveCanvas.ActualWidth, 0, 1);
        double start = ratio * _musicDur;
        MusicStartBox.Text = start.ToString("0.0");
        WaveInfo.Text = $"总时长 {_musicDur:0.0} 秒 · 从 {start:0.0} 秒开始";
        DrawWaveform();
    }

    private void Wave_MouseDown(object sender, MouseButtonEventArgs e)
    {
        _waveDragging = true;
        WaveCanvas.CaptureMouse();
        WaveSeek(e);
    }

    private void Wave_MouseMove(object sender, MouseEventArgs e)
    {
        if (_waveDragging) WaveSeek(e);
    }

    private void Wave_MouseUp(object sender, MouseButtonEventArgs e)
    {
        _waveDragging = false;
        WaveCanvas.ReleaseMouseCapture();
    }

    private void MusicStart_TextChanged(object sender, TextChangedEventArgs e)
    {
        if (_peaks.Length > 0) DrawWaveform();
    }

    private void Preview_Click(object sender, RoutedEventArgs e)
    {
        if (_music == null) return;
        if (_playTimer != null) { StopPreview(); return; }
        _player.Open(new Uri(_music));
        _player.Position = TimeSpan.FromSeconds(MusicStart);
        _player.Play();
        BtnPreview.Content = "■ 停止";
        _playTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(90) };
        _playTimer.Tick += (_, _) =>
        {
            double pos = _player.Position.TotalSeconds;
            if (_musicDur > 0 && pos >= _musicDur - 0.1) { StopPreview(); return; }
            DrawWaveform(pos);
        };
        _playTimer.Start();
    }

    private void StopPreview()
    {
        _playTimer?.Stop();
        _playTimer = null;
        _player.Stop();
        BtnPreview.Content = "▶ 试听";
        DrawWaveform();
    }

    // ---------- 引擎参数 ----------
    private int Year => int.TryParse(YearBox.Text.Trim(), out int y) ? y : 2026;

    private string CommonArgs()
    {
        var sb = new StringBuilder();
        foreach (string p in _photos) sb.Append($" \"{p}\"");
        sb.Append($" --year {Year}");
        sb.Append($" --title \"{TitleBox.Text.Trim()}\"");
        sb.Append($" --aspect {_aspect}");
        sb.Append($" --beats-per-photo {_beatsPerPhoto}");
        sb.Append($" --photo-motion {_photoMotion}");
        if (_cropWatermark) sb.Append(" --crop-watermark");
        double dur = double.TryParse(DurationBox.Text.Trim(), out double custom) && custom > 0
            ? custom : _targetDuration;
        if (dur > 0) sb.Append($" --target-duration {dur:0.##}");
        sb.Append($" --per-photo {_beatsPerPhoto * 0.38:0.00}");
        sb.Append($" --cover-style {_coverStyle} --intro-card {_introCard} --intro-particles {_introParticles} --intro-bg {_introBg} --intro-card-anim {_introCardAnim} --intro-title-anim {_introTitleAnim} --intro-year-anim {_introYearAnim}");
        if (_elementPath.Length > 0) sb.Append($" --intro-element \"{_elementPath}\" --intro-element-pos {_elementPos} --intro-element-size {_elementSize:0.00}");
        sb.Append($" --accent {_accent}");
        sb.Append($" --cover-subtitle \"{CoverSubtitle.Text.Trim()}\"");
        sb.Append($" --cover-index {Math.Max(0, _selected)}");
        return sb.ToString();
    }

    private string WriteTempText(string name, string text)
    {
        string dir = Path.Combine(Path.GetTempPath(), "annual-summary");
        Directory.CreateDirectory(dir);
        string path = Path.Combine(dir, name);
        File.WriteAllText(path, text, new UTF8Encoding(false));
        return path;
    }

    // ---------- 封面预览 ----------
    private async void CoverPreview_Click(object sender, RoutedEventArgs e)
    {
        if (_photos.Count == 0) { ShowToast("先添加照片"); return; }
        BtnCoverPreview.IsEnabled = false;
        BtnCoverPreview.Content = "生成中…";
        try
        {
            string cover = Path.Combine(Path.GetTempPath(), "annual-summary", "cover-preview.jpg");
            Directory.CreateDirectory(Path.GetDirectoryName(cover)!);
            string size = _aspect == "horizontal" ? "--width 960 --height 540" : "--width 540 --height 960";
            string args = $"\"{Engine.CorePath(BaseDir)}\"{CommonArgs()} {size} --cover-only --cover-out \"{cover}\"";
            int exit = await Engine.RunAsync(BaseDir, args, _ => { }, CancellationToken.None);
            if (exit == 0 && File.Exists(cover))
            {
                var bmp = new BitmapImage();
                using (var fs = new FileStream(cover, FileMode.Open, FileAccess.Read,
                                               FileShare.ReadWrite))
                {
                    bmp.BeginInit();
                    bmp.CacheOption = BitmapCacheOption.OnLoad;
                    bmp.StreamSource = fs;
                    bmp.EndInit();
                }
                bmp.Freeze();
                CoverPreview.Source = bmp;
                CoverHint.Visibility = Visibility.Collapsed;
                // 翻页式入场
                var flip = new DoubleAnimation(0.05, 1, TimeSpan.FromMilliseconds(520))
                { EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut } };
                CoverScale.BeginAnimation(ScaleTransform.ScaleXProperty, flip);
                ShowToast("封面预览已更新");
            }
            else ShowToast("封面生成失败，检查照片后重试");
        }
        catch (Exception ex) { ShowToast("出错了：" + ex.Message); }
        finally
        {
            BtnCoverPreview.IsEnabled = true;
            BtnCoverPreview.Content = "刷新封面预览";
        }
    }

    // ---------- 生成 ----------
    private async void Generate_Click(object sender, RoutedEventArgs e)
    {
        if (_generating)
        {
            _cancel?.Cancel();
            return;
        }
        if (_photos.Count == 0) { ShowToast("先把照片拖进来"); return; }

        Directory.CreateDirectory(OutDir);
        string stamp = DateTime.Now.ToString("yyyyMMdd-HHmmss");
        string outPath = Path.Combine(OutDir, $"{Year}年度总结-{stamp}.mp4");
        string coverPath = Path.Combine(OutDir, $"{Year}年度总结-封面-{stamp}.jpg");

        var sb = new StringBuilder();
        sb.Append($"\"{Engine.CorePath(BaseDir)}\"{CommonArgs()}");
        sb.Append($" -o \"{outPath}\" --cover-out \"{coverPath}\"");
        if (_music != null)
        {
            sb.Append($" --music \"{_music}\" --beat-mode {_beatMode}");
            if (double.TryParse(MusicStartBox.Text.Trim(), out double start) && start > 0)
                sb.Append($" --music-start {start:0.##}");
            if (!string.IsNullOrWhiteSpace(LyricsBox.Text))
                sb.Append($" --lyrics \"{WriteTempText("lyrics.txt", LyricsBox.Text)}\"");
        }
        if (!string.IsNullOrWhiteSpace(CaptionsBox.Text))
            sb.Append($" --captions \"{WriteTempText("captions.txt", CaptionsBox.Text)}\"");
        if (!string.IsNullOrWhiteSpace(CreditsBox.Text))
            sb.Append($" --credits \"{WriteTempText("credits.txt", CreditsBox.Text)}\"");

        _generating = true;
        _cancel = new CancellationTokenSource();
        BtnGenerate.Content = "取消生成";
        SetProgress(0);
        StatusText.Text = "正在分析音乐节拍…";

        var frameRe = new Regex(@"渲染中\s*(\d+)%");
        try
        {
            int exit = await Engine.RunAsync(BaseDir, sb.ToString(), line =>
            {
                Dispatcher.Invoke(() =>
                {
                    var m = frameRe.Match(line);
                    if (m.Success)
                    {
                        int pct = int.Parse(m.Groups[1].Value);
                        SetProgress(pct / 100.0);
                        StatusText.Text = $"渲染中 {pct}%";
                    }
                    else if (line.Contains("卡点") || line.Contains("BPM") ||
                             line.Contains("分析") || line.Contains("封面"))
                    {
                        StatusText.Text = line.Trim();
                    }
                });
            }, _cancel.Token);

            if (_cancel.IsCancellationRequested)
            {
                StatusText.Text = "已取消";
                SetProgress(0);
            }
            else if (exit == 0 && File.Exists(outPath))
            {
                _lastOutput = outPath;
                SetProgress(1);
                StatusText.Text = "完成：" + Path.GetFileName(outPath);
                ShowToast("视频生成好了，在「输出」文件夹里");
                Process.Start(new ProcessStartInfo("explorer.exe",
                    $"/select,\"{outPath}\"") { UseShellExecute = true });
            }
            else
            {
                StatusText.Text = "生成失败，请检查照片和音乐文件";
                ShowToast("生成失败");
            }
        }
        catch (Exception ex)
        {
            StatusText.Text = "出错了：" + ex.Message;
        }
        finally
        {
            _generating = false;
            BtnGenerate.Content = "生成视频";
        }
    }

    private void SetProgress(double fraction)
    {
        double target = Math.Max(0, Math.Min(1, fraction)) *
                        ((FrameworkElement)ProgressFill.Parent).ActualWidth;
        var anim = new DoubleAnimation(target, TimeSpan.FromMilliseconds(280))
        { EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut } };
        ProgressFill.BeginAnimation(WidthProperty, anim);
    }

    private void OpenOut_Click(object sender, RoutedEventArgs e)
    {
        Directory.CreateDirectory(OutDir);
        Process.Start(new ProcessStartInfo("explorer.exe", $"\"{OutDir}\"")
        { UseShellExecute = true });
    }
}
