#define UNICODE
#define _UNICODE

#include <windows.h>
#include <shellapi.h>

#include <algorithm>
#include <string>
#include <vector>

namespace {

std::wstring module_path() {
    std::vector<wchar_t> buffer(32768, L'\0');
    const DWORD size = GetModuleFileNameW(nullptr, buffer.data(), static_cast<DWORD>(buffer.size()));
    if (size == 0 || size >= buffer.size()) {
        return L"";
    }
    return std::wstring(buffer.data(), size);
}

std::wstring parent_dir(const std::wstring& path) {
    if (path.empty()) {
        return L"";
    }
    const std::wstring::size_type pos = path.find_last_of(L"\\/");
    if (pos == std::wstring::npos) {
        return L"";
    }
    if (pos == 2 && path.size() >= 3 && path[1] == L':') {
        return path.substr(0, 3);
    }
    if (pos == 0) {
        return path.substr(0, 1);
    }
    return path.substr(0, pos);
}

std::wstring join_path(const std::wstring& left, const std::wstring& right) {
    if (left.empty()) {
        return right;
    }
    const wchar_t last = left.back();
    if (last == L'\\' || last == L'/') {
        return left + right;
    }
    return left + L"\\" + right;
}

bool is_regular_file(const std::wstring& path) {
    const DWORD attrs = GetFileAttributesW(path.c_str());
    return attrs != INVALID_FILE_ATTRIBUTES && (attrs & FILE_ATTRIBUTE_DIRECTORY) == 0;
}

std::wstring find_pythonw(const std::wstring& launcher_path) {
    std::wstring current = parent_dir(launcher_path);
    for (int depth = 0; depth < 6 && !current.empty(); ++depth) {
        const std::wstring direct = join_path(current, L"pythonw.exe");
        if (is_regular_file(direct)) {
            return direct;
        }
        const std::wstring nested = join_path(join_path(current, L"python"), L"pythonw.exe");
        if (is_regular_file(nested)) {
            return nested;
        }
        const std::wstring next = parent_dir(current);
        if (next.empty() || next == current) {
            break;
        }
        current = next;
    }
    return L"";
}

std::wstring quote_windows_arg(const std::wstring& arg) {
    if (arg.empty()) {
        return L"\"\"";
    }
    if (arg.find_first_of(L" \t\n\v\"") == std::wstring::npos) {
        return arg;
    }

    std::wstring out = L"\"";
    std::size_t backslashes = 0;
    for (const wchar_t ch : arg) {
        if (ch == L'\\') {
            ++backslashes;
            continue;
        }
        if (ch == L'\"') {
            out.append(backslashes * 2 + 1, L'\\');
            out.push_back(L'\"');
            backslashes = 0;
            continue;
        }
        out.append(backslashes, L'\\');
        backslashes = 0;
        out.push_back(ch);
    }
    out.append(backslashes * 2, L'\\');
    out.push_back(L'\"');
    return out;
}

std::wstring format_windows_error(DWORD code) {
    wchar_t* buffer = nullptr;
    const DWORD flags = FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS;
    const DWORD size = FormatMessageW(
        flags,
        nullptr,
        code,
        MAKELANGID(LANG_NEUTRAL, SUBLANG_DEFAULT),
        reinterpret_cast<wchar_t*>(&buffer),
        0,
        nullptr);
    if (size == 0 || buffer == nullptr) {
        return L"Windows error " + std::to_wstring(code);
    }
    std::wstring text(buffer, size);
    LocalFree(buffer);
    while (!text.empty() && (text.back() == L'\r' || text.back() == L'\n')) {
        text.pop_back();
    }
    return text;
}

void show_error(const std::wstring& message) {
    MessageBoxW(nullptr, message.c_str(), L"Molevia", MB_OK | MB_ICONERROR | MB_SETFOREGROUND);
}

}  // namespace

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
    const std::wstring executable = module_path();
    if (executable.empty()) {
        show_error(L"Molevia.exe could not determine its own path.");
        return 1;
    }

    const std::wstring pythonw = find_pythonw(executable);
    if (pythonw.empty()) {
        show_error(
            L"Molevia could not locate pythonw.exe near the launcher.\n\n"
            L"Reinstall the Molevia wheel into the intended Python environment, then start the "
            L"Molevia.exe placed in that environment's Scripts directory.");
        return 2;
    }

    int argc = 0;
    LPWSTR* argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (argv == nullptr) {
        show_error(L"Molevia could not parse the launcher command line.");
        return 3;
    }

    std::wstring command_line = quote_windows_arg(pythonw) + L" -m molecule_editor";
    for (int i = 1; i < argc; ++i) {
        command_line += L" ";
        command_line += quote_windows_arg(argv[i]);
    }
    LocalFree(argv);

    if (!SetEnvironmentVariableW(L"MOLEVIA_LAUNCHER_PATH", executable.c_str())) {
        show_error(L"Molevia could not publish its launcher path to the Python process.");
        return 4;
    }

    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION process{};
    std::vector<wchar_t> mutable_command(command_line.begin(), command_line.end());
    mutable_command.push_back(L'\0');

    const BOOL ok = CreateProcessW(
        pythonw.c_str(),
        mutable_command.data(),
        nullptr,
        nullptr,
        FALSE,
        CREATE_UNICODE_ENVIRONMENT,
        nullptr,
        nullptr,
        &startup,
        &process);

    if (!ok) {
        const DWORD code = GetLastError();
        show_error(
            L"Molevia could not start Python.\n\npythonw.exe:\n" + pythonw +
            L"\n\n" + format_windows_error(code));
        return 5;
    }

    CloseHandle(process.hThread);
    CloseHandle(process.hProcess);
    return 0;
}
