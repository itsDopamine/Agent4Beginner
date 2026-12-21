/**
 * 食谱卡片组件（结构化菜谱结果的富展示，按需使用）
 */
import {ChefHat, Clock3, ExternalLink} from "lucide-react";
import type {Recipe} from "@/types/recipe";
import styles from "./RecipeCard.module.css";
import {cx} from "@/utils/classes";

interface RecipeCardProps {
    recipe: Recipe;
}

export function RecipeCard({recipe}: RecipeCardProps) {
    return (
        <div className={cx(styles, "recipe-card")}>
            <div className={cx(styles, "recipe-card__head")}>
                <div>
                    <div className={cx(styles, "recipe-card__heading")}>
                        <h3 className={cx(styles, "recipe-card__title")}>{recipe.title}</h3>
                        {recipe.score !== undefined && (
                            <span className={cx(styles, "recipe-card__score")}>{recipe.score}/5</span>
                        )}
                    </div>
                    {recipe.reason && <p className={cx(styles, "recipe-card__reason")}>{recipe.reason}</p>}
                    <div className={cx(styles, "recipe-card__meta")}>
                        {recipe.difficulty && (
                            <span>
                                <ChefHat size={13}/>
                                {recipe.difficulty}
                            </span>
                        )}
                        {recipe.cooking_time && (
                            <span>
                                <Clock3 size={13}/>
                                {recipe.cooking_time}
                            </span>
                        )}
                    </div>
                </div>
                {recipe.url && (
                    <a
                        href={recipe.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className={cx(styles, "recipe-card__link")}
                        aria-label={`查看${recipe.title}的原文`}
                    >
                        <ExternalLink size={17}/>
                    </a>
                )}
            </div>

            {recipe.steps && recipe.steps.length > 0 && (
                <div>
                    <h4 className={cx(styles, "recipe-card__section-title")}>制作步骤</h4>
                    <ol className={cx(styles, "recipe-card__steps")}>
                        {recipe.steps.map((step, index) => (
                            <li key={index}>{step}</li>
                        ))}
                    </ol>
                </div>
            )}

            {recipe.seasonings && recipe.seasonings.length > 0 && (
                <div>
                    <h4 className={cx(styles, "recipe-card__section-title")}>所需调料</h4>
                    <p className={cx(styles, "recipe-card__seasonings")}>{recipe.seasonings.join("、")}</p>
                </div>
            )}
        </div>
    );
}
