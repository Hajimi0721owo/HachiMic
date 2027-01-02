using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Forms.Integration;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Threading;
using Microsoft.Win32;
using Forms = System.Windows.Forms;

namespace HachiMicControl
{
    internal sealed class VoiceFlyout : Window
    {
        [DllImport("dwmapi.dll")]
        static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);

        readonly VoiceController controller;
        readonly Action refresh;
        readonly DispatcherTimer timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(300) };
        readonly Dictionary<string, object> changes = new Dictionary<string, object>();
        readonly StackPanel panel;
        readonly Slider volume, speed;
        readonly TextBlock percent, rate, hint, message, badge;
        readonly Button power;
        readonly ComboBox voices;
        readonly ToggleButton meow, chinese;
        readonly RadioButton[] lengths;
        VoiceStatus state;
        bool syncing, pinned, dark, noTempo;
        int query;
        public DateTime LastDeactivatedUtc { get; private set; }

        public VoiceFlyout(VoiceController controller, Action toggle, Action refresh, bool? testDark = null)
        {
            this.controller = controller;
            this.refresh = refresh;
            Title = "哈基麦语音";
            WindowStyle = WindowStyle.None;
            ResizeMode = ResizeMode.NoResize;
            ShowInTaskbar = false;
            Topmost = true;
            SizeToContent = SizeToContent.Height;
            Width = 368;
            UseLayoutRounding = SnapsToDevicePixels = true;
            TextOptions.SetTextFormattingMode(this, TextFormattingMode.Display);
            FontFamily = new FontFamily("Segoe UI Variable Text, Microsoft YaHei UI, Segoe UI");
            FontSize = 13;
            ApplyTheme(testDark ?? IsDark());
            panel = (StackPanel)XamlReader.Parse(Layout);
            Content = panel;
            volume = Find<Slider>("Volume");
            speed = Find<Slider>("Speed");
            percent = Find<TextBlock>("Percent");
            rate = Find<TextBlock>("Rate");
            hint = Find<TextBlock>("Hint");
            message = Find<TextBlock>("Message");
            badge = Find<TextBlock>("Badge");
            power = Find<Button>("Power");
            voices = Find<ComboBox>("Voices");
            meow = Find<ToggleButton>("Meow");
            chinese = Find<ToggleButton>("Chinese");
            lengths = new[] { Find<RadioButton>("Fast"), Find<RadioButton>("Normal"), Find<RadioButton>("Full") };

            SourceInitialized += delegate { ApplyFrame(); };
            ElementHost.EnableModelessKeyboardInterop(this);
            PreviewKeyDown += delegate(object sender, KeyEventArgs e)
            {
                if (e.Key == Key.Escape) { e.Handled = true; Dismiss(); }
            };
            Deactivated += delegate
            {
                if (pinned || voices.IsDropDownOpen || !IsVisible) return;
                LastDeactivatedUtc = DateTime.UtcNow;
                Dismiss();
            };
            Closing += delegate { ++query; Save(); };
            Closed += delegate { timer.Stop(); };
            Find<Grid>("Header").MouseLeftButtonDown += delegate
            {
                double x = Left, y = Top;
                DragMove();
                if (Left != x || Top != y) pinned = true;
            };
            Find<Button>("Dismiss").Click += delegate { Dismiss(); };
            power.Click += delegate { Run(toggle, ""); };
            Find<Button>("Release").Click += delegate { Run(controller.MuteAndStopEngine, "正在释放显存…"); };
            Find<Button>("Studio").Click += delegate
            {
                Run(delegate
                {
                    message.Text = controller.OpenStudio(delegate
                    {
                        if (!Dispatcher.HasShutdownStarted && !Dispatcher.HasShutdownFinished)
                            Dispatcher.BeginInvoke(refresh);
                    }, delegate(string feedback)
                    {
                        if (Dispatcher.HasShutdownStarted || Dispatcher.HasShutdownFinished) return;
                        Dispatcher.BeginInvoke((Action)delegate
                        {
                            message.Text = feedback;
                            refresh();
                        });
                    });
                }, "");
            };
            Find<Button>("Preview").Click += delegate
            {
                Run(delegate
                {
                    string error = controller.StartPreview();
                    message.Text = error.Length > 0 ? error : state.ServerRunning ? "已请求试听，请稍候" : "正在唤醒语音并试听…";
                }, "");
            };
            Find<Button>("Reset").Click += delegate
            {
                volume.Value = 100;
                speed.Value = 1;
                changes["volume"] = 100;
                changes["speed"] = 1.0;
                Save();
            };
            timer.Tick += delegate { Save(); };
            volume.ValueChanged += delegate { Edit("volume", (int)Math.Round(volume.Value)); };
            speed.ValueChanged += delegate { Edit("speed", Math.Round(speed.Value, 2)); };
            foreach (var slider in new[] { volume, speed })
            {
                slider.AddHandler(Mouse.PreviewMouseUpEvent, new MouseButtonEventHandler(delegate { Save(); }), true);
                slider.LostMouseCapture += delegate { Save(); };
            }
            meow.Click += delegate { Commit("meow_style", meow.IsChecked == true); };
            chinese.Click += delegate { Commit("chinese_speech_mode", chinese.IsChecked == true); };
            foreach (var item in lengths)
                item.Click += delegate { Commit("max_chars", Int32.Parse((string)item.Tag)); };
            voices.DropDownOpened += delegate { QueryVoices(); };
            voices.SelectionChanged += delegate
            {
                var option = voices.SelectedItem as VoiceOption;
                if (!syncing && option != null && option.Id != state.Voice) Commit("voice", option.Id);
            };
        }

        T Find<T>(string name) where T : FrameworkElement { return (T)panel.FindName(name); }

        static bool IsDark()
        {
            try
            {
                return object.Equals(Registry.GetValue(
                    @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                    "AppsUseLightTheme", 1), 0);
            }
            catch (Exception) { return false; }
        }

        void ApplyTheme(bool night)
        {
            dark = night;
            Paint("Base", "#F5F6F8", "#1C1E24");
            Paint("Card", "#FFFFFF", "#252830");
            Paint("Edge", "#E5E7EB", "#323744");
            Paint("Ink", "#111827", "#F3F4F6");
            Paint("Sub", "#6B7280", "#9CA3AF");
            Paint("Green", "#059669", "#10B981");
            Paint("Orange", "#EA580C", "#F97316");
            Paint("Blue", "#2563EB", "#3B82F6");
            Paint("Rail", "#D5DAE2", "#454C59");
            Paint("Hover", "#EAF0FA", "#383F4E");
            SetResourceReference(BackgroundProperty, "Base");
            SetResourceReference(ForegroundProperty, "Ink");
            ApplyFrame();
        }

        void Paint(string key, string light, string night)
        {
            Resources[key] = new SolidColorBrush((Color)ColorConverter.ConvertFromString(dark ? night : light));
        }

        void ApplyFrame()
        {
            IntPtr handle = new WindowInteropHelper(this).Handle;
            if (handle == IntPtr.Zero) return;
            try
            {
                int round = 2, mode = dark ? 1 : 0;
                var color = ((SolidColorBrush)Resources["Edge"]).Color;
                int border = color.R | (color.G << 8) | (color.B << 16);
                DwmSetWindowAttribute(handle, 33, ref round, 4);
                DwmSetWindowAttribute(handle, 20, ref mode, 4);
                DwmSetWindowAttribute(handle, 34, ref border, 4);
            }
            catch (Exception) { /* Older Windows may lack DWM. */ }
        }

        public void Present(VoiceStatus status)
        {
            bool night = IsDark();
            if (dark != night) ApplyTheme(night);
            SyncFromStatus(status);
            if (!pinned)
            {
                new WindowInteropHelper(this).EnsureHandle();
                Anchor();
            }
            Show();
            if (!pinned) Anchor();
            Activate();
            power.Focus();
            QueryVoices();
        }

        public void Dismiss()
        {
            ++query;
            voices.IsDropDownOpen = false;
            if (Save()) Hide();
        }

        void Run(Action action, string feedback)
        {
            if (!Save()) return;
            try
            {
                message.Text = feedback;
                action();
                refresh();
            }
            catch (Exception ex) { message.Text = ex.Message; }
        }

        void Edit(string key, object value)
        {
            if (syncing) return;
            changes[key] = value;
            Readouts();
            timer.Stop();
            timer.Start();
        }

        void Commit(string key, object value)
        {
            changes[key] = value;
            Save();
        }

        bool Save()
        {
            timer.Stop();
            if (changes.Count == 0) return true;
            try
            {
                controller.UpdatePreferences(changes);
                changes.Clear();
                message.Text = "已自动保存，下一句生效";
                refresh();
                return true;
            }
            catch (Exception ex)
            {
                message.Text = "保存失败，" + ex.Message;
                return false;
            }
        }

        void Readouts()
        {
            percent.Text = volume.Value == 0 ? "0% 无声" : volume.Value.ToString("0") + "%";
            rate.Text = noTempo ? "1.00 倍" : speed.Value.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture) + " 倍";
        }

        void SelectVoice(string id)
        {
            foreach (VoiceOption option in voices.Items)
                if (option.Id == id) { voices.SelectedItem = option; return; }
            voices.SelectedIndex = voices.Items.Add(new VoiceOption { Id = id, Name = id });
        }

        void QueryVoices()
        {
            if (!state.ConfigValid) return;
            int ticket = ++query, port = state.Port;
            ThreadPool.QueueUserWorkItem(delegate
            {
                var info = controller.QueryEngineInfo(port);
                Dispatcher.BeginInvoke((Action)delegate
                {
                    if (ticket != query || !IsVisible) return;
                    syncing = true;
                    try
                    {
                        noTempo = info.Online && !info.TempoSupported;
                        speed.IsEnabled = !noTempo;
                        hint.Visibility = noTempo ? Visibility.Visible : Visibility.Collapsed;
                        Readouts();
                        voices.Items.Clear();
                        foreach (var option in info.Voices) voices.Items.Add(option);
                        SelectVoice(state.Voice);
                        if (!pinned) Anchor();
                    }
                    finally { syncing = false; }
                });
            });
        }

        internal void Anchor()
        {
            var area = Forms.Screen.FromPoint(Forms.Cursor.Position).WorkingArea;
            var source = PresentationSource.FromVisual(this) ?? HwndSource.FromHwnd(new WindowInteropHelper(this).Handle);
            var target = source.CompositionTarget;
            var pixels = new Rect(area.X, area.Y, area.Width, area.Height);
            var bounds = new MatrixTransform(target.TransformFromDevice).TransformBounds(pixels);
            // Move the hidden HWND onto the destination monitor before reading its DPI.
            if (!IsVisible)
            {
                Left = Math.Max(bounds.Left, bounds.Right - Width - 12);
                Top = bounds.Top;
                bounds = new MatrixTransform(target.TransformFromDevice).TransformBounds(pixels);
            }
            panel.Measure(new Size(Width, Double.PositiveInfinity));
            if (IsVisible) UpdateLayout();
            Left = Math.Max(bounds.Left, bounds.Right - Width - 12);
            Top = Math.Max(bounds.Top, bounds.Bottom - panel.DesiredSize.Height - 12);
        }

        public void SyncFromStatus(VoiceStatus s)
        {
            bool changed = state != null && (state.Port != s.Port || state.ServerRunning != s.ServerRunning || state.ConfigValid != s.ConfigValid);
            if (IsVisible && IsDark() != dark) ApplyTheme(!dark);
            state = s;
            bool busy = s.BusyState == "starting" || (s.BusyState == "stopping" && !s.Muted);
            bool failed = !s.Muted && !busy && !s.ServerRunning && s.LastError != "";
            string tone = s.Muted || failed ? "Orange" : busy || !s.ServerRunning ? "Blue" : "Green";
            badge.Text = s.Muted ? "已暂停" : busy ? "准备中…" : s.Volume == 0 ? "音量 0%" : s.ServerRunning ? "在线" : "待命";
            badge.SetResourceReference(TextBlock.ForegroundProperty, tone);
            Find<Border>("Tint").SetResourceReference(Border.BackgroundProperty, tone);
            Find<System.Windows.Shapes.Ellipse>("Dot").SetResourceReference(System.Windows.Shapes.Shape.FillProperty, tone);
            power.SetResourceReference(BackgroundProperty, tone);
            power.Content = s.Muted ? "🔇  朗读已暂停 · 点此开启" : busy ? "⏳  语音准备中…" :
                failed ? "⚠️  启动失败 · 点此重试" : "🎙  朗读已开启 · 点此暂停";
            power.IsEnabled = s.ConfigValid && !busy;
            Find<Border>("Sound").IsEnabled = Find<Border>("StyleCard").IsEnabled =
                Find<Grid>("Actions").IsEnabled = s.ConfigValid;
            Find<Button>("Release").IsEnabled = s.BusyState != "stopping";
            if (s.LastError != "" && changes.Count == 0) message.Text = s.LastError;
            else if (message.Text == (string)message.Tag) message.Text = "";
            message.Tag = s.LastError;
            if (!s.ConfigValid) { ++query; return; }
            syncing = true;
            try
            {
                if (!volume.IsMouseCaptureWithin && !changes.ContainsKey("volume")) volume.Value = s.Volume;
                if (!speed.IsMouseCaptureWithin && !changes.ContainsKey("speed")) speed.Value = s.Speed;
                Readouts();
                meow.IsChecked = s.MeowStyle;
                chinese.IsChecked = s.ChineseSpeechMode;
                foreach (var item in lengths) item.IsChecked = (string)item.Tag == s.MaxChars.ToString();
                if (changed) voices.Items.Clear();
                if (!voices.IsDropDownOpen) SelectVoice(s.Voice);
            }
            finally { syncing = false; }
            if (changed && IsVisible) QueryVoices();
        }

        const string Layout = @"
<StackPanel xmlns=""http://schemas.microsoft.com/winfx/2006/xaml/presentation""
 xmlns:x=""http://schemas.microsoft.com/winfx/2006/xaml"" Margin=""16,12,16,14"">
 <StackPanel.Resources>
  <Style TargetType=""Button"">
   <Setter Property=""Height"" Value=""36""/>
   <Setter Property=""Background"" Value=""{DynamicResource Card}""/>
   <Setter Property=""Foreground"" Value=""{DynamicResource Ink}""/>
   <Setter Property=""BorderBrush"" Value=""{DynamicResource Edge}""/>
   <Setter Property=""BorderThickness"" Value=""1""/>
   <Setter Property=""Template"">
    <Setter.Value>
     <ControlTemplate TargetType=""Button"">
      <Grid>
       <Border CornerRadius=""9"" Background=""{TemplateBinding Background}"" BorderThickness=""{TemplateBinding BorderThickness}"" BorderBrush=""{TemplateBinding BorderBrush}""/>
       <Border x:Name=""wash"" Background=""{DynamicResource Ink}"" CornerRadius=""9"" Opacity=""0""/>
       <ContentPresenter HorizontalAlignment=""Center"" VerticalAlignment=""Center""/>
      </Grid>
      <ControlTemplate.Triggers>
       <Trigger Property=""IsMouseOver"" Value=""True""><Setter TargetName=""wash"" Property=""Opacity"" Value="".08""/></Trigger>
       <Trigger Property=""IsPressed"" Value=""True""><Setter TargetName=""wash"" Property=""Opacity"" Value="".16""/></Trigger>
       <Trigger Property=""IsEnabled"" Value=""False""><Setter Property=""Opacity"" Value="".65""/></Trigger>
      </ControlTemplate.Triggers>
     </ControlTemplate>
    </Setter.Value>
   </Setter>
  </Style>
  <Style x:Key=""tile"" TargetType=""Border"">
   <Setter Property=""Background"" Value=""{DynamicResource Card}""/>
   <Setter Property=""BorderBrush"" Value=""{DynamicResource Edge}""/>
   <Setter Property=""BorderThickness"" Value=""1""/>
   <Setter Property=""CornerRadius"" Value=""12""/>
   <Setter Property=""Padding"" Value=""15,12""/>
   <Setter Property=""Margin"" Value=""0,10,0,0""/>
  </Style>
  <Style x:Key=""number"" TargetType=""TextBlock"">
   <Setter Property=""FontFamily"" Value=""Consolas, Microsoft YaHei UI""/>
   <Setter Property=""FontWeight"" Value=""Bold""/>
   <Setter Property=""HorizontalAlignment"" Value=""Right""/>
   <Setter Property=""Foreground"" Value=""{DynamicResource Blue}""/>
  </Style>
  <ControlTemplate x:Key=""bar"" TargetType=""RepeatButton"">
   <Grid Background=""Transparent"">
    <Border Height=""6"" CornerRadius=""3"" Background=""{TemplateBinding Background}"" Margin=""-3,0""/>
   </Grid>
  </ControlTemplate>
  <Style TargetType=""Slider"">
   <Setter Property=""Height"" Value=""28""/>
   <Setter Property=""IsMoveToPointEnabled"" Value=""True""/>
   <Setter Property=""IsSnapToTickEnabled"" Value=""True""/>
   <Setter Property=""Template"">
    <Setter.Value>
     <ControlTemplate TargetType=""Slider"">
      <Grid Background=""Transparent"">
       <Border Height=""6"" Margin=""6,0"" CornerRadius=""3"" Background=""{DynamicResource Rail}""/>
       <Track x:Name=""PART_Track"">
        <Track.DecreaseRepeatButton><RepeatButton Focusable=""False"" Template=""{StaticResource bar}"" Background=""{DynamicResource Blue}"" Command=""Slider.DecreaseLarge""/></Track.DecreaseRepeatButton>
        <Track.Thumb>
         <Thumb Width=""18"" Height=""18"">
          <Thumb.Template>
           <ControlTemplate TargetType=""Thumb"">
            <Ellipse x:Name=""knob"" Fill=""{DynamicResource Blue}"" Stroke=""White"" StrokeThickness=""3"">
             <Ellipse.Effect><DropShadowEffect BlurRadius=""3"" ShadowDepth=""1"" Opacity="".32""/></Ellipse.Effect>
            </Ellipse>
            <ControlTemplate.Triggers>
             <Trigger Property=""IsMouseOver"" Value=""True""><Setter TargetName=""knob"" Property=""StrokeThickness"" Value=""2""/></Trigger>
             <Trigger Property=""IsDragging"" Value=""True""><Setter TargetName=""knob"" Property=""StrokeThickness"" Value=""4""/></Trigger>
            </ControlTemplate.Triggers>
           </ControlTemplate>
          </Thumb.Template>
         </Thumb>
        </Track.Thumb>
        <Track.IncreaseRepeatButton><RepeatButton Focusable=""False"" Template=""{StaticResource bar}"" Background=""Transparent"" Command=""Slider.IncreaseLarge""/></Track.IncreaseRepeatButton>
       </Track>
      </Grid>
      <ControlTemplate.Triggers>
       <Trigger Property=""IsEnabled"" Value=""False""><Setter Property=""Opacity"" Value="".4""/></Trigger>
      </ControlTemplate.Triggers>
     </ControlTemplate>
    </Setter.Value>
   </Setter>
  </Style>
  <Style TargetType=""ToggleButton"">
   <Setter Property=""Height"" Value=""36""/>
   <Setter Property=""Template"">
    <Setter.Value>
     <ControlTemplate TargetType=""ToggleButton"">
      <Grid Background=""Transparent"">
       <ContentPresenter VerticalAlignment=""Center""/>
       <Border x:Name=""pill"" Width=""42"" Height=""23"" HorizontalAlignment=""Right"" CornerRadius=""12"" Background=""{DynamicResource Sub}"">
        <Ellipse x:Name=""ball"" Width=""17"" Height=""17"" Margin=""3"" Fill=""White"" HorizontalAlignment=""Left""/>
       </Border>
      </Grid>
      <ControlTemplate.Triggers>
       <Trigger Property=""IsChecked"" Value=""True"">
        <Setter TargetName=""pill"" Property=""Background"" Value=""{DynamicResource Green}""/>
        <Setter TargetName=""ball"" Property=""HorizontalAlignment"" Value=""Right""/>
       </Trigger>
       <Trigger Property=""IsMouseOver"" Value=""True""><Setter TargetName=""pill"" Property=""Opacity"" Value="".82""/></Trigger>
      </ControlTemplate.Triggers>
     </ControlTemplate>
    </Setter.Value>
   </Setter>
  </Style>
  <Style TargetType=""RadioButton"">
   <Setter Property=""Foreground"" Value=""{DynamicResource Sub}""/>
   <Setter Property=""Template"">
    <Setter.Value>
     <ControlTemplate TargetType=""RadioButton"">
      <Border x:Name=""segment"" CornerRadius=""16"" Background=""Transparent"" Height=""32"">
       <ContentPresenter HorizontalAlignment=""Center"" VerticalAlignment=""Center""/>
      </Border>
      <ControlTemplate.Triggers>
       <Trigger Property=""IsMouseOver"" Value=""True""><Setter TargetName=""segment"" Property=""Background"" Value=""{DynamicResource Hover}""/></Trigger>
       <Trigger Property=""IsChecked"" Value=""True"">
        <Setter TargetName=""segment"" Property=""Background"" Value=""{DynamicResource Blue}""/>
        <Setter Property=""Foreground"" Value=""White""/>
        <Setter Property=""FontWeight"" Value=""SemiBold""/>
       </Trigger>
      </ControlTemplate.Triggers>
     </ControlTemplate>
    </Setter.Value>
   </Setter>
  </Style>
  <Style TargetType=""ComboBoxItem"">
   <Setter Property=""Foreground"" Value=""{DynamicResource Ink}""/>
   <Setter Property=""Template"">
    <Setter.Value>
     <ControlTemplate TargetType=""ComboBoxItem"">
      <Border x:Name=""row"" Background=""Transparent"" CornerRadius=""6"" Padding=""10,7"">
       <ContentPresenter/>
      </Border>
      <ControlTemplate.Triggers>
       <Trigger Property=""IsHighlighted"" Value=""True""><Setter TargetName=""row"" Property=""Background"" Value=""{DynamicResource Hover}""/></Trigger>
       <Trigger Property=""IsSelected"" Value=""True"">
        <Setter TargetName=""row"" Property=""Background"" Value=""{DynamicResource Blue}""/>
        <Setter Property=""Foreground"" Value=""White""/>
       </Trigger>
      </ControlTemplate.Triggers>
     </ControlTemplate>
    </Setter.Value>
   </Setter>
  </Style>
  <Style TargetType=""ComboBox"">
   <Setter Property=""Foreground"" Value=""{DynamicResource Ink}""/>
   <Setter Property=""Template"">
    <Setter.Value>
     <ControlTemplate TargetType=""ComboBox"">
      <Grid>
       <ToggleButton Focusable=""False"" ClickMode=""Press"" IsChecked=""{Binding IsDropDownOpen,RelativeSource={RelativeSource TemplatedParent},Mode=TwoWay}"">
        <ToggleButton.Template>
         <ControlTemplate TargetType=""ToggleButton"">
          <Border x:Name=""field"" Background=""{DynamicResource Base}"" BorderBrush=""{DynamicResource Edge}"" BorderThickness=""1"" CornerRadius=""8"">
           <Path Data=""M0,0 L5,5 10,0"" Stroke=""{DynamicResource Sub}"" StrokeThickness=""1.6"" HorizontalAlignment=""Right"" VerticalAlignment=""Center"" Margin=""0,0,12,0""/>
          </Border>
          <ControlTemplate.Triggers>
           <Trigger Property=""IsMouseOver"" Value=""True""><Setter TargetName=""field"" Property=""BorderBrush"" Value=""{DynamicResource Blue}""/></Trigger>
          </ControlTemplate.Triggers>
         </ControlTemplate>
        </ToggleButton.Template>
       </ToggleButton>
       <ContentPresenter Margin=""11,0,32,0"" VerticalAlignment=""Center"" IsHitTestVisible=""False"" Content=""{TemplateBinding SelectionBoxItem}"" />
       <Popup x:Name=""PART_Popup"" Placement=""Bottom"" AllowsTransparency=""True"" IsOpen=""{TemplateBinding IsDropDownOpen}"">
        <Border Width=""{Binding ActualWidth,RelativeSource={RelativeSource TemplatedParent}}"" Margin=""0,3"" CornerRadius=""10"" Padding=""4"" Background=""{DynamicResource Card}"" BorderBrush=""{DynamicResource Edge}"" BorderThickness=""1"">
         <ScrollViewer MaxHeight=""185"" HorizontalScrollBarVisibility=""Disabled"" VerticalScrollBarVisibility=""Hidden"">
          <ItemsPresenter/>
         </ScrollViewer>
        </Border>
       </Popup>
      </Grid>
     </ControlTemplate>
    </Setter.Value>
   </Setter>
  </Style>
 </StackPanel.Resources>
 <Grid Name=""Header"" Background=""Transparent"" Height=""34"">
  <StackPanel Orientation=""Horizontal"" VerticalAlignment=""Center"">
   <Ellipse Name=""Dot"" Width=""9"" Height=""9"" Margin=""3,0,9,0""/>
   <TextBlock Text=""哈基麦语音"" FontWeight=""SemiBold"" FontSize=""18""/>
   <Grid Margin=""10,0,0,0"">
    <Border Name=""Tint"" CornerRadius=""12"" Opacity="".13""/>
    <TextBlock Name=""Badge"" FontSize=""12"" FontWeight=""SemiBold"" Margin=""10,3""/>
   </Grid>
  </StackPanel>
  <Button Name=""Dismiss"" Content=""✕"" Width=""32"" Height=""32"" HorizontalAlignment=""Right"" Background=""Transparent"" BorderThickness=""0""/>
 </Grid>
 <Button Name=""Power"" Height=""46"" Margin=""0,10,0,0"" FontSize=""15"" FontWeight=""SemiBold"" BorderThickness=""0"" Foreground=""White""/>
 <Border Name=""Sound"" Style=""{StaticResource tile}"">
  <StackPanel>
   <Grid><TextBlock Text=""🔊  音量""/><TextBlock Name=""Percent"" Style=""{StaticResource number}""/></Grid>
   <Slider Name=""Volume"" Maximum=""100"" TickFrequency=""1"" SmallChange=""1""/>
   <Grid Margin=""0,6,0,0""><TextBlock Text=""⏱  语速""/><TextBlock Name=""Rate"" Style=""{StaticResource number}""/></Grid>
   <Slider Name=""Speed"" Minimum=""0.70"" Maximum=""1.50"" TickFrequency=""0.05"" SmallChange=""0.05"" LargeChange=""0.10""/>
   <TextBlock Name=""Hint"" Visibility=""Collapsed"" Text=""未检测到 FFmpeg，当前为 1.00 倍原速"" Foreground=""{DynamicResource Sub}"" FontSize=""11""/>
   <DockPanel Margin=""0,8,0,0"">
    <TextBlock Text=""🎵  音色"" VerticalAlignment=""Center"" Width=""75""/>
    <ComboBox Name=""Voices""/>
   </DockPanel>
  </StackPanel>
 </Border>
 <Border Name=""StyleCard"" Style=""{StaticResource tile}"">
  <StackPanel>
   <ToggleButton Name=""Meow"" Content=""🐱  「喵」口癖""/>
   <ToggleButton Name=""Chinese"" Content=""🗣️  中文口语化""/>
   <Border Background=""{DynamicResource Edge}"" Height=""1"" Margin=""0,7,0,10""/>
   <TextBlock Text=""朗读字数"" Margin=""1,0,0,8""/>
   <Border Background=""{DynamicResource Base}"" CornerRadius=""20"" Padding=""3"">
    <UniformGrid Rows=""1"">
     <RadioButton Name=""Fast"" Tag=""60"" Content=""60字 极速""/>
     <RadioButton Name=""Normal"" Tag=""85"" Content=""85字 推荐""/>
     <RadioButton Name=""Full"" Tag=""120"" Content=""120字 完整""/>
    </UniformGrid>
   </Border>
  </StackPanel>
 </Border>
 <Grid Name=""Actions"" Margin=""0,12,0,0"">
  <Grid.ColumnDefinitions><ColumnDefinition Width=""96""/><ColumnDefinition Width=""96""/><ColumnDefinition Width=""80""/><ColumnDefinition/></Grid.ColumnDefinitions>
  <Button Name=""Preview"" Content=""🎧 试听效果"" Background=""{DynamicResource Blue}"" Foreground=""White"" BorderThickness=""0"" Margin=""0,0,5,0""/>
  <Button Name=""Release"" Grid.Column=""1"" Content=""⏹ 释放显存"" Margin=""0,0,5,0""/>
  <Button Name=""Studio"" Grid.Column=""2"" Content=""🌐 工作室"" Margin=""0,0,5,0""/>
  <Button Name=""Reset"" Grid.Column=""3"" Content=""↩ 重置""/>
 </Grid>
 <TextBlock Name=""Message"" Margin=""3,10,3,0"" Foreground=""{DynamicResource Sub}"" FontSize=""12"" Height=""18"" TextTrimming=""CharacterEllipsis"" ToolTip=""{Binding Text, RelativeSource={RelativeSource Self}}""/>
</StackPanel>";
    }
}
