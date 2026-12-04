// Setup-Cycles-GPU - one-click Cycles-on-the-GPU installer for AMD gfx803 (Polaris) cards.
//
// Installs, into an existing Blender 5.3 x64 install:
//   <root>\nvcuda.dll                    ZLUDA 3.9.6 (rocm5), version gate patched to 13000
//   <root>\amd_comgr_2.dll               copied from the AMD driver in System32
//   <root>\<ver>\scripts\addons_core\cycles\lib\kernel_sm_86.cubin.zst
//                                        Cycles PTX built from Blender's own sources
//   <root>\<ver>\scripts\startup\gpu_guard.py
//                                        always-on guard, so Cycles asks for the GPU by default
//
// Every file it overwrites is backed up next to the original as .orig, and --uninstall restores
// them. Nothing else on the system is touched.
//
// Build: see build_installer.ps1 in this folder (csc, no external dependency).

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

static class Setup
{
    const string TOOL_VERSION = "1.0";
    const string TARGET_BLENDER = "5.3";

    // Substituted by build_installer.ps1 with the real SHA256 of each payload file.
    const string KERNEL_SHA = "__KERNEL_SHA__";
    const string NVCUDA_SHA = "__NVCUDA_SHA__";
    const string GUARD_SHA = "__GUARD_SHA__";

    const string KERNEL_FILE = "kernel_sm_86.cubin.zst";
    const string GUARD_FILE = "gpu_guard.py";
    const string NVCUDA_FILE = "nvcuda.dll";
    const string COMGR_FILE = "amd_comgr_2.dll";

    // cuDriverGetVersion's `mov dword ptr [rcx], imm32`: 12040 -> 13000.
    static readonly byte[] PATTERN_OLD = { 0xC7, 0x01, 0x08, 0x2F, 0x00, 0x00 };
    static readonly byte[] PATTERN_NEW = { 0xC7, 0x01, 0xC8, 0x32, 0x00, 0x00 };

    static int _checks;
    static int _failures;

    // ------------------------------------------------------------------ entry

    static int Main(string[] args)
    {
        Console.Title = "Cycles on the GPU - installer";
        try { Console.OutputEncoding = Encoding.UTF8; } catch { }

        string blenderArg = null;
        bool uninstall = false, check = false, noPause = false, noGuard = false;

        for (int i = 0; i < args.Length; i++)
        {
            string a = args[i];
            if (a == "--blender" && i + 1 < args.Length) blenderArg = args[++i];
            else if (a == "--uninstall") uninstall = true;
            else if (a == "--check") check = true;
            else if (a == "--no-guard") noGuard = true;
            else if (a == "-y" || a == "--yes" || a == "--nopause") noPause = true;
            else if (a == "-h" || a == "--help" || a == "/?") { Usage(); return 0; }
            else if (a.StartsWith("-")) { Console.WriteLine("unknown option: " + a); Usage(); return 1; }
            else blenderArg = a;  // a dropped folder / blender.exe
        }

        Banner();

        string root = FindBlenderRoot(blenderArg);
        if (root == null)
        {
            Console.WriteLine("Blender was not found.");
            Console.WriteLine("Install Blender " + TARGET_BLENDER + " x64, or drag its folder onto this exe,");
            Console.WriteLine("or run:  Setup-Cycles-GPU.exe --blender \"C:\\path\\to\\Blender " + TARGET_BLENDER + "\"");
            return Pause(noPause, 2);
        }

        string version;
        string lib, startup;
        if (!ResolveLayout(root, out version, out lib, out startup))
        {
            Console.WriteLine("Blender found at " + root + ", but there is no <version>\\scripts\\addons_core\\cycles\\lib");
            Console.WriteLine("under it - this does not look like an official Blender 5.x install.");
            return Pause(noPause, 3);
        }
        if (version != TARGET_BLENDER)
        {
            Console.WriteLine("Blender found at " + root + " is version " + version + ".");
            Console.WriteLine("This build carries a Cycles kernel for " + TARGET_BLENDER + " only: the kernel ABI changes");
            Console.WriteLine("between minor versions, so a " + TARGET_BLENDER + " kernel cannot be mixed into " + version + ".");
            Console.WriteLine("Install Blender " + TARGET_BLENDER + " next to it (both can coexist) and run this again.");
            return Pause(noPause, 3);
        }

        Console.WriteLine("Blender   : " + root);
        Console.WriteLine("Version   : " + version);
        Console.WriteLine("Kernel    : " + Path.Combine(lib, KERNEL_FILE));
        Console.WriteLine("Guard     : " + (noGuard ? "(skipped)" : Path.Combine(startup, GUARD_FILE)));
        Console.WriteLine();

        if (uninstall) return Pause(noPause, Uninstall(root, lib, startup));

        if (check) return Pause(noPause, CheckState(root, lib));

        // ---- preconditions -------------------------------------------------
        foreach (var p in Process.GetProcessesByName("blender"))
        {
            Console.WriteLine("Blender is running (pid " + p.Id + "). Close it and run this again -");
            Console.WriteLine("the files it uses cannot be replaced while it holds them.");
            return Pause(noPause, 4);
        }

        string comgr = Path.Combine(Environment.SystemDirectory, "amd_comgr.dll");
        if (!File.Exists(comgr))
        {
            Console.WriteLine("amd_comgr.dll was not found in " + Environment.SystemDirectory + ".");
            Console.WriteLine("That file ships with the AMD graphics driver, so install/update the AMD");
            Console.WriteLine("Adrenalin driver first (it is the Vulkan + HIP runtime this GPU uses).");
            return Pause(noPause, 5);
        }

        // ---- install -------------------------------------------------------
        string work = Path.Combine(Path.GetTempPath(), "cycles-gpu-" + Guid.NewGuid().ToString("N").Substring(0, 8));
        Directory.CreateDirectory(work);
        try
        {
            Directory.CreateDirectory(lib);
            Directory.CreateDirectory(startup);

            Section("[1/6] kernel");
            string kernelPath = Path.Combine(lib, KERNEL_FILE);
            Backup(kernelPath);
            Extract("kernel.zst", kernelPath);
            Expect(kernelPath, KERNEL_SHA, "kernel PTX");

            Section("[2/6] nvcuda.dll (ZLUDA)");
            string nvcuda = Path.Combine(root, NVCUDA_FILE);
            Backup(nvcuda);
            Extract("nvcuda.dll", nvcuda);
            Expect(nvcuda, NVCUDA_SHA, "ZLUDA nvcuda.dll");
            Section("[3/6] driver version gate");
            PatchVersionGate(nvcuda);

            Section("[4/6] amd_comgr_2.dll");
            string comgrDst = Path.Combine(root, COMGR_FILE);
            // no backup: this is a byte-for-byte copy of the file the driver already installed, so
            // uninstall just deletes it (and a 105 MB .orig would be pure waste)
            File.Copy(comgr, comgrDst, true);
            Console.WriteLine("  copied from " + comgr);

            Section("[5/6] startup guard");
            if (noGuard)
            {
                Console.WriteLine("  skipped (--no-guard)");
            }
            else
            {
                string guardPath = Path.Combine(startup, GUARD_FILE);
                Backup(guardPath);
                Extract("guard.py", guardPath);
                Expect(guardPath, GUARD_SHA, "gpu_guard.py");
            }

            Section("[6/6] summary");
            Console.WriteLine("  " + KERNEL_FILE + "  " + Size(kernelPath) + " B");
            Console.WriteLine("  " + NVCUDA_FILE + "  " + Size(nvcuda) + " B  (reports CUDA 13000)");
            Console.WriteLine("  " + COMGR_FILE + "  " + Size(comgrDst) + " B");
            if (!noGuard) Console.WriteLine("  " + GUARD_FILE + "  " + Size(Path.Combine(startup, GUARD_FILE)) + " B");

            string log = Path.Combine(root, "zluda-cycles-install.txt");
            File.WriteAllText(log, InstallLog(root, lib, noGuard), Encoding.UTF8);
            Console.WriteLine("  install record: " + log);
            Console.WriteLine();

            Console.WriteLine("Done. Open Blender, set the render engine to Cycles, and render.");
            Console.WriteLine("With --debug-cycles the log prints:");
            Console.WriteLine();
            Console.WriteLine("  Path tracing on: <your GPU> [ZLUDA] (CUDA)");
            Console.WriteLine();
            Console.WriteLine("First render after this takes ~2-3 minutes while ZLUDA JIT-compiles the");
            Console.WriteLine("kernel; after that it is cached per kernel hash.");
            return Pause(noPause, 0);
        }
        catch (Exception ex)
        {
            Console.WriteLine();
            Console.WriteLine("FAILED: " + ex.Message);
            if (_failures > 0) Console.WriteLine("(one or more verification checks did not match)");
            return Pause(noPause, 6);
        }
        finally
        {
            try { Directory.Delete(work, true); } catch { }
        }
    }

    // ------------------------------------------------------------------ payload

    static void Extract(string name, string dst)
    {
        Assembly asm = Assembly.GetExecutingAssembly();
        string res = asm.GetManifestResourceNames().FirstOrDefault(n => n.EndsWith("." + name, StringComparison.OrdinalIgnoreCase));
        if (res == null) throw new Exception("embedded payload '" + name + "' is missing from this build");
        using (Stream s = asm.GetManifestResourceStream(res))
        using (FileStream f = new FileStream(dst, FileMode.Create, FileAccess.Write))
        {
            s.CopyTo(f);
        }
        Console.WriteLine("  wrote " + dst);
    }

    static void Backup(string path)
    {
        if (!File.Exists(path)) return;
        string bak = path + ".orig";
        if (File.Exists(bak)) { Console.WriteLine("  backup already present: " + Path.GetFileName(bak)); return; }
        File.Copy(path, bak);
        Console.WriteLine("  backup -> " + Path.GetFileName(bak));
    }

    static void PatchVersionGate(string path)
    {
        byte[] data = File.ReadAllBytes(path);
        int nOld, nNew;
        int oldAt = FindAll(data, PATTERN_OLD, out nOld);
        int newAt = FindAll(data, PATTERN_NEW, out nNew);

        if (nNew == 1 && nOld == 0)
        {
            Console.WriteLine("  already reports 13000 (offset 0x" + newAt.ToString("X") + ") - nothing to do");
            return;
        }
        if (nOld != 1 || nNew != 0)
            throw new Exception("nvcuda.dll has " + nOld + " original and " + nNew +
                                " patched version-gate sites (expected 1 and 0); wrong or modified build");

        Array.Copy(PATTERN_NEW, 0, data, oldAt, PATTERN_NEW.Length);
        File.WriteAllBytes(path, data);
        Console.WriteLine("  patched 0x" + oldAt.ToString("X") + ": cuDriverGetVersion 12040 -> 13000");
    }

    // Returns the offset of the first match and reports how many there are.
    static int FindAll(byte[] hay, byte[] needle, out int count)
    {
        count = 0;
        int first = -1;
        for (int i = 0; i <= hay.Length - needle.Length; i++)
        {
            bool ok = true;
            for (int j = 0; j < needle.Length; j++)
                if (hay[i + j] != needle[j]) { ok = false; break; }
            if (ok) { count++; if (first < 0) first = i; }
        }
        return first;
    }

    static void Expect(string path, string sha, string what)
    {
        _checks++;
        string got = Sha256(path);
        if (string.Equals(got, sha, StringComparison.OrdinalIgnoreCase))
        {
            Console.WriteLine("  " + what + " sha256 OK (" + got.Substring(0, 16) + "...)");
            return;
        }
        _failures++;
        throw new Exception(what + " sha256 mismatch: got " + got + ", expected " + sha);
    }

    static string Sha256(string path)
    {
        using (SHA256 h = SHA256.Create())
        using (FileStream f = File.OpenRead(path))
        {
            byte[] d = h.ComputeHash(f);
            StringBuilder sb = new StringBuilder();
            foreach (byte b in d) sb.Append(b.ToString("x2"));
            return sb.ToString();
        }
    }

    static string Size(string path) { return new FileInfo(path).Length.ToString("N0"); }

    // ------------------------------------------------------------------ layout

    static string FindBlenderRoot(string arg)
    {
        if (!string.IsNullOrEmpty(arg))
        {
            string p = arg.Trim().Trim('"');
            if (File.Exists(p)) p = Path.GetDirectoryName(p);
            if (File.Exists(Path.Combine(p, "blender.exe"))) return p;
            return null;
        }

        var bases = new List<string>();
        Add(bases, Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Blender Foundation");
        Add(bases, Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Blender Foundation");
        Add(bases, Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs"), "Blender Foundation");

        var found = new List<string>();
        foreach (string b in bases)
        {
            if (!Directory.Exists(b)) continue;
            foreach (string d in Directory.GetDirectories(b))
                if (File.Exists(Path.Combine(d, "blender.exe"))) found.Add(d);
        }

        // portable / zip install on PATH
        string pathVar = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (string d in pathVar.Split(';'))
        {
            if (string.IsNullOrWhiteSpace(d)) continue;
            try { if (File.Exists(Path.Combine(d.Trim(), "blender.exe"))) found.Add(d.Trim()); }
            catch { }
        }

        if (found.Count == 0) return null;
        return found.OrderByDescending(VersionKey).First();
    }

    static void Add(List<string> l, string a, string b)
    {
        if (string.IsNullOrEmpty(a)) return;
        l.Add(Path.Combine(a, b));
    }

    static int VersionKey(string dir)
    {
        Match m = Regex.Match(Path.GetFileName(dir.TrimEnd('\\')), @"(\d+)[.\- ](\d+)");
        if (!m.Success) return -1;
        return int.Parse(m.Groups[1].Value) * 1000 + int.Parse(m.Groups[2].Value);
    }

    static bool ResolveLayout(string root, out string version, out string lib, out string startup)
    {
        version = null; lib = null; startup = null;
        int bestKey = -1;
        foreach (string d in Directory.GetDirectories(root))
        {
            string name = Path.GetFileName(d);
            if (!Regex.IsMatch(name, @"^\d+\.\d+$")) continue;
            string l = Path.Combine(d, "scripts", "addons_core", "cycles", "lib");
            if (!Directory.Exists(l)) continue;
            int key = int.Parse(name.Split('.')[0]) * 1000 + int.Parse(name.Split('.')[1]);
            if (key > bestKey)
            {
                bestKey = key;
                version = name;
                lib = l;
                startup = Path.Combine(d, "scripts", "startup");
            }
        }
        return version != null;
    }

    // ------------------------------------------------------------------ modes

    static int CheckState(string root, string lib)
    {
        Console.WriteLine("current state:");
        RowNvcuda(Path.Combine(root, NVCUDA_FILE));
        Row(COMGR_FILE, Path.Combine(root, COMGR_FILE), null);
        Row(KERNEL_FILE, Path.Combine(lib, KERNEL_FILE), KERNEL_SHA);
        Row(GUARD_FILE, Path.Combine(root, TARGET_BLENDER, "scripts", "startup", GUARD_FILE), GUARD_SHA);
        Console.WriteLine();
        Console.WriteLine(_failures == 0 ? "state: fully installed" : "state: not installed / partially installed");
        return _failures == 0 ? 0 : 1;
    }

    // nvcuda.dll is the one file that is deliberately modified after extraction, so accept both the
    // pristine upstream hash and a correctly patched copy.
    static void RowNvcuda(string path)
    {
        string pad = NVCUDA_FILE.PadRight(26);
        if (!File.Exists(path)) { Console.WriteLine("  " + pad + "missing"); _failures++; return; }
        string got = Sha256(path);
        if (string.Equals(got, NVCUDA_SHA, StringComparison.OrdinalIgnoreCase))
        {
            Console.WriteLine("  " + pad + "ok (pristine)  " + got.Substring(0, 16));
            return;
        }
        byte[] d = File.ReadAllBytes(path);
        int nOld, nNew;
        FindAll(d, PATTERN_OLD, out nOld);
        FindAll(d, PATTERN_NEW, out nNew);
        bool ok = nOld == 0 && nNew == 1;
        Console.WriteLine("  " + pad + (ok ? "ok (patched)   " : "CHANGED        ") + got.Substring(0, 16));
        if (!ok) _failures++;
    }

    static void Row(string label, string path, string expect)
    {
        if (!File.Exists(path)) { Console.WriteLine("  " + label.PadRight(26) + " missing"); _failures++; return; }
        string got = Sha256(path);
        bool ok = expect == null || string.Equals(got, expect, StringComparison.OrdinalIgnoreCase);
        if (expect != null && !ok) _failures++;
        Console.WriteLine("  " + label.PadRight(26) + (ok ? "ok      " : "CHANGED ") + got.Substring(0, 16) + "  " + path);
    }

    static int Uninstall(string root, string lib, string startup)
    {
        Console.WriteLine("removing the GPU setup:");
        Restore(Path.Combine(lib, KERNEL_FILE));
        Remove(Path.Combine(root, NVCUDA_FILE), true);
        Remove(Path.Combine(root, COMGR_FILE), false);
        Restore(Path.Combine(startup, GUARD_FILE));
        Console.WriteLine("done - Blender is back to its stock files.");
        Console.WriteLine("(userpref may still have device=GPU; the guard that forces it is gone.)");
        return 0;
    }

    static void Restore(string path)
    {
        string bak = path + ".orig";
        if (File.Exists(bak))
        {
            File.Copy(bak, path, true);
            Console.WriteLine("  restored " + Path.GetFileName(path));
            File.Delete(bak);
        }
        else if (File.Exists(path))
        {
            File.Delete(path);
            Console.WriteLine("  removed  " + Path.GetFileName(path));
        }
    }

    static void Remove(string path, bool restoreIfBackup)
    {
        if (restoreIfBackup) { Restore(path); return; }
        if (File.Exists(path)) { File.Delete(path); Console.WriteLine("  removed  " + Path.GetFileName(path)); }
        string bak = path + ".orig";
        if (File.Exists(bak)) File.Delete(bak);
    }

    static string InstallLog(string root, string lib, bool noGuard)
    {
        StringBuilder sb = new StringBuilder();
        sb.AppendLine("Cycles on the GPU - install record");
        sb.AppendLine("tool      : Setup-Cycles-GPU " + TOOL_VERSION);
        sb.AppendLine("date      : " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));
        sb.AppendLine("blender   : " + root);
        sb.AppendLine("kernel    : " + Path.Combine(lib, KERNEL_FILE));
        sb.AppendLine("kernel sha: " + Sha256(Path.Combine(lib, KERNEL_FILE)));
        sb.AppendLine("nvcuda sha: " + Sha256(Path.Combine(root, NVCUDA_FILE)) + "  (after version patch)");
        sb.AppendLine("guard     : " + (noGuard ? "not installed" : Path.Combine(root, TARGET_BLENDER, "scripts", "startup", GUARD_FILE)));
        sb.AppendLine();
        sb.AppendLine("Undo everything:  Setup-Cycles-GPU.exe --uninstall");
        sb.AppendLine("Kernel comes from Blender's own unmodified cycles/source, built with NVRTC;");
        sb.AppendLine("it is GPL-2.0-or-later like Cycles. Sources + build scripts:");
        sb.AppendLine("https://github.com/ZachDreamZ/blender-cycles-zluda-gfx803");
        return sb.ToString();
    }

    // ------------------------------------------------------------------ ui

    static void Banner()
    {
        Console.WriteLine();
        Console.WriteLine("===============================================================");
        Console.WriteLine("  Cycles on the GPU - AMD gfx803 (RX 470/480/570/580/590, Fury)");
        Console.WriteLine("  Blender " + TARGET_BLENDER + " x64 - ZLUDA + prebuilt Cycles kernel");
        Console.WriteLine("===============================================================");
        Console.WriteLine();
    }

    static void Section(string s)
    {
        Console.WriteLine();
        Console.WriteLine(s);
    }

    static int Pause(bool noPause, int code)
    {
        if (!noPause)
        {
            Console.WriteLine();
            Console.WriteLine("Press Enter to close...");
            try { Console.ReadLine(); } catch { }
        }
        return code;
    }

    static void Usage()
    {
        Banner();
        Console.WriteLine("usage: Setup-Cycles-GPU.exe [options] [blender folder]");
        Console.WriteLine();
        Console.WriteLine("  --blender <path>   Blender " + TARGET_BLENDER + " install folder or blender.exe");
        Console.WriteLine("  --check            report what is installed, change nothing");
        Console.WriteLine("  --uninstall        restore every file this tool replaced");
        Console.WriteLine("  --no-guard         do not install the always-on startup guard");
        Console.WriteLine("  -y, --nopause      do not wait for Enter at the end");
        Console.WriteLine();
        Console.WriteLine("With no arguments it finds Blender " + TARGET_BLENDER + " in the default locations.");
    }
}
