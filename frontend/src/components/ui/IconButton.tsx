import type {ButtonHTMLAttributes} from "react";
import styles from "./IconButton.module.css";
import {cx} from "@/utils/classes";

export function IconButton({type = "button", className, ...props}: ButtonHTMLAttributes<HTMLButtonElement>) {
    return (
        <button
            type={type}
            className={[cx(styles, "icon-button"), className].filter(Boolean).join(" ")}
            {...props}
        />
    );
}
