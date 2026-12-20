export type ClassDictionary = Readonly<Record<string, string>>;

/**
 * 拼接 CSS Module 的类名；未在模块中声明的名称（如全局主题类、Tailwind 动画类）原样保留。
 */
export function cx(
    styles: ClassDictionary,
    ...names: Array<string | false | null | undefined>
): string {
    return names
        .filter((name): name is string => Boolean(name))
        .map((name) => styles[name] ?? name)
        .join(" ");
}
