/**
 * 食谱卡片组件
 */
import { Recipe } from "@/types/chat";
import { ExternalLink, Clock3, ChefHat } from "lucide-react";

interface RecipeCardProps {
  recipe: Recipe;
}

export function RecipeCard({ recipe }: RecipeCardProps) {
  return (
    <div className="recipe-card">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0 flex-1">
          <div className="mb-1 flex items-center gap-2">
            <h3 className="recipe-title">{recipe.title}</h3>
            {recipe.score !== undefined && (
              <span className="score-pill">{recipe.score}/5</span>
            )}
          </div>
          {recipe.reason && (
            <p className="mb-2 text-sm text-[var(--ink-muted)]">{recipe.reason}</p>
          )}
          <div className="recipe-meta">
            {recipe.difficulty && (
              <span className="inline-flex items-center gap-1">
                <ChefHat size={13} />
                {recipe.difficulty}
              </span>
            )}
            {recipe.cooking_time && (
              <span className="inline-flex items-center gap-1">
                <Clock3 size={13} />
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
            className="text-[var(--clay)] transition-colors hover:text-[var(--tomato)]"
            aria-label={`查看${recipe.title}的原文`}
          >
            <ExternalLink size={17} />
          </a>
        )}
      </div>

      {recipe.steps && recipe.steps.length > 0 && (
        <div>
          <h4 className="recipe-section-title">制作步骤</h4>
          <ol className="list-decimal space-y-1 pl-5 text-sm text-[var(--ink-muted)]">
            {recipe.steps.map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ol>
        </div>
      )}

      {recipe.seasonings && recipe.seasonings.length > 0 && (
        <div>
          <h4 className="recipe-section-title">所需调料</h4>
          <p className="text-sm text-[var(--ink-muted)]">
            {recipe.seasonings.join("、")}
          </p>
        </div>
      )}
    </div>
  );
}
