# Партер · Бронирование мест в кинотеатре

## Задание для дизайна и разработки

Ты — senior UX/UI-дизайнер и frontend-разработчик. Спроектируй русскоязычный сайт кинотеатра «Партер» на React и TypeScript. Помоги зрителю выбрать удобное кресло, оценить вид на экран и забронировать его за несколько действий. Используй действующие сервисы FastAPI команды.

Первый экран объединяет афишу, время сеанса, зал и переход к местам. Покажи на схеме каждый ряд, проход, экран и состояния кресел. На телефоне держи номер выбранного места, цену и кнопку подтверждения под рукой. Сохрани выбор при входе. Если другой зритель занял кресло, объясни, что произошло, и дай выбрать другое. Покажи номер брони, оставшееся время и доступную отмену.

Для афиши используй оригинальный космический пейзаж. На тёмном фоне выдели основное действие ярким оранжевым. Сочетай выразительные заголовки Unbounded с простым текстом Golos Text. Анимируй появление заголовка, свет на горизонте и выбор кресла. В Three.js собери объёмный зал со ступенями, подсветкой проходов и отдельными креслами. Дай зрителю сравнить вид с нескольких мест. Сохрани доступность с клавиатуры, поддержку уменьшенного движения и возможность выбрать место без WebGL.

## Материалы

Встроенный генератор ImageGen создал оригинальную панораму для вымышленного фильма «Орбита». В проекте используется [оптимизированный WebP](../frontend/src/assets/orbit.webp) размером 2172 × 724 пикселя. Надписи, элементы управления и логотип сделаны отдельно. Объёмный зал строится из геометрии Three.js в [cinemaScene.ts](../frontend/src/components/cinemaScene.ts). Панорама служит изображением на киноэкране.

## Промпт для афиши

Create a premium photographic blockbuster science-fiction movie key art, an extremely WIDE 3:1 panoramic frame without text, no interface, full-bleed. High budget IMAX film VFX plate, visually extraordinary, sharp cinematic photography. Extreme horizontal composition. On the RIGHT side: one massive heroic human astronaut in a worn off-white and charcoal pressure suit, in three-quarter profile facing LEFT, looking slightly up. Waist up, shoulder details, pipes, backpack, locks, hard metallic helmet with dark glossy obsidian-gold reflective glass visor facing left, the face behind the glass completely invisible. The helmet's center is at x=72%, y=42%, helmet very large, spans 53% of frame height, breathtaking fine suit details. The curved visor reflects a burning orange horizon and distant jagged volcanic ridges. Behind the helmet a colossal black eclipsed planet in the upper right, rimmed in a thin brilliant fiery tangerine corona, a graceful curved semicircular arc of glowing atmosphere framing the astronaut. Near the center, a hot golden orange sun glints just over distant volcanic mountain peaks. Dramatic rusty crimson haze across the center-right in the distance. Deep indigo-black shadows and cold silvery highlights on the suit contrast with intense tangerine rim light. Sparse dust in the beam and a few tiny stars. The lower part of the frame has layers of dark craggy mountain silhouettes dissolving to black. Left 42 percent of the frame is deliberately extremely dark charcoal-black open sky with faint stars, a soft smoky texture, and very dim distant mountains, enough negative space for a website heading that will be added later. Keep important details on the RIGHT between 50% and 92% of the width. Extreme widescreen cinematic sci fi art direction, shot on anamorphic 65mm film, tangible realism, clean high contrast with subtle film grain, cinema advertising photography, rich gradients. No writing anywhere, no titles, no letters or numbers, no watermarks, no insignia or logos, no design elements, no borders, no letterbox black bars. Original character and setting.

## Проверка бронирования

1. Откройте зал в двух независимых браузерах. Выберите одно свободное кресло в обоих окнах.
2. В первом окне войдите в аккаунт. Убедитесь, что номер ряда и места сохранился, а таймер ещё не запущен.
3. Подтвердите бронь и проверьте таймер. Дождитесь обновления второго окна. Оно должно показать занятое место и снять выбор.
4. В первом окне откройте «Мои билеты», вернитесь к брони и отмените её. Проверьте, что кресло снова доступно в обоих окнах.

Афиша иллюстрирует один сеанс. Сервер ведёт один общий зал, одна бронь удерживает одно кресло. Подробности запуска, режим локальной работы без платежей и описание API приведены в [FRONTEND.md](FRONTEND.md).
