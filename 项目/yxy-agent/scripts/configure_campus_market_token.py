from __future__ import annotations

import tkinter as tk
import winreg
from tkinter import messagebox


def main() -> None:
    root = tk.Tk()
    root.title("云小助 · 校园集市连接")
    root.geometry("520x340")
    root.resizable(False, False)
    root.configure(bg="#f5f8f7")

    card = tk.Frame(root, bg="#ffffff", padx=26, pady=24,
                    highlightthickness=1, highlightbackground="#dce7e3")
    card.pack(fill="both", expand=True, padx=18, pady=18)

    tk.Label(card, text="连接云南大学校园集市", bg="#ffffff", fg="#173b36",
             font=("Microsoft YaHei UI", 16, "bold")).pack(anchor="w")
    tk.Label(
        card,
        text=("请粘贴已登录请求中的 X-Sc-Od 令牌。输入内容不会显示，"
              "只保存在当前 Windows 用户环境中；不会写入项目文件或聊天。"),
        bg="#ffffff", fg="#596b67", justify="left", wraplength=455,
        font=("Microsoft YaHei UI", 10),
    ).pack(anchor="w", pady=(10, 18))

    entry = tk.Entry(card, show="●", font=("Consolas", 11), relief="solid",
                     bd=1, highlightthickness=1, highlightbackground="#dce7e3")
    entry.pack(fill="x", ipady=8)
    entry.focus_set()

    status = tk.Label(card, text="", bg="#ffffff", fg="#167c72",
                      font=("Microsoft YaHei UI", 9))
    status.pack(anchor="w", pady=(9, 0))

    def save_token() -> None:
        token = entry.get().strip()
        if not token:
            messagebox.showwarning("还没有输入令牌", "请输入 X-Sc-Od 令牌。", parent=root)
            return
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                winreg.SetValueEx(key, "ZANAO_TOKEN", 0, winreg.REG_SZ, token)
                winreg.SetValueEx(key, "ZANAO_SCHOOL_ALIAS", 0, winreg.REG_SZ, "ynu")
        except OSError:
            entry.delete(0, tk.END)
            messagebox.showerror(
                "保存失败", "Windows 没有保存令牌。请稍后再试或联系我排查。", parent=root)
            return

        entry.delete(0, tk.END)
        status.config(text="已保存在本机。回到云小助后即可提问校园集市。")
        messagebox.showinfo(
            "配置完成", "令牌已保存在当前 Windows 用户环境中。\n"
            "回到云小助，重新询问校园集市即可。", parent=root)
        root.destroy()

    button = tk.Button(
        card, text="保存到本机", command=save_token,
        bg="#167c72", fg="#ffffff", activebackground="#12675f",
        activeforeground="#ffffff", relief="flat", cursor="hand2",
        font=("Microsoft YaHei UI", 10, "bold"), padx=16, pady=8,
    )
    button.pack(anchor="e", pady=(16, 0))
    root.bind("<Return>", lambda _event: save_token())
    root.mainloop()


if __name__ == "__main__":
    main()
