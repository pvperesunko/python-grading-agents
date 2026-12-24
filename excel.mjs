import {createRequire} from "node:module";
import {pathToFileURL} from "node:url";
import {writeFile} from "node:fs/promises";
import {json} from "node:stream/consumers";

const path = createRequire(process.execPath).resolve("@oai/artifact-tool");
const {Workbook, SpreadsheetFile} = await import(pathToFileURL(path));
const data = await json(process.stdin);
const book = Workbook.create();
const font = {name:"Helvetica Neue", size:10, color:"#233B50"};
const views = [];

function literal(v) {
  if (typeof v !== "string") return v;
  if (v.length > 32767) throw new Error("Текст превышает размер ячейки Excel");
  return v.startsWith("=") ? "'" + v : v;
}

function sheet(name, id, title, headers, widths, rows, note="") {
  const s = book.worksheets.add(name);
  s.showGridLines = false;
  const r = address => s.getRange(address);
  const last = String.fromCharCode(65 + headers.length);
  const end = 5 + rows.length;
  r("A1").format.columnWidth = 2.83203125;
  widths.forEach((v,i) => s.getCell(0,i+1).format.columnWidth = v);
  r("B2:B3").values = [[data.day ? title + " по заданию " + data.task.at(-1) + " за " + data.day.split("-").reverse().join(".") : title],[name]];
  if (note) r("C3").values = [[note]];
  const address = "B5:" + last + end;
  r(address).values = [headers, ...rows.map(row => row.map(literal))];
  if (rows.length) {
    const table = s.tables.add(address,true,id);
    table.style = "TableStyleLight1";
    table.showFilterButton = true;
    r("B6:"+last+end).format.wrapText = true;
  }
  if (end > 20) s.freezePanes.freezeRows(5);
  r("B2:"+last+end).format = {font,verticalAlignment:"center"};
  r("B2:"+last+"2").format = {
    font:{...font,bold:true,size:14},rowHeight:24,
    borders:{bottom:{style:"thin",color:"#336B87"}}
  };
  r("B5:"+last+"5").format = {
    font:{...font,bold:true},horizontalAlignment:"center",fill:"#F2F2F2",rowHeight:14
  };
  rows.forEach((row,i) => {
    const cells = r("B"+(i+6)+":"+last+(i+6));
    const lines = Math.max(...row.map((value,j) => String(value).split("\n")
      .reduce((sum,t) => sum+Math.max(1,Math.ceil(t.length/(widths[j]*0.76))),0)));
    cells.format.rowHeight = Math.min(405,15*lines+5);
    cells.format.fill = i%2 ? "#EDF4F8" : "#FFFFFF";
  });
  views.push({name,id,range:"A1:"+last+end});
  return r;
}

if (data.totals) {
  const end = data.totals.length + 5;
  const r = sheet("Ведомость","Summary","Лучшие оценки по заданиям",
    ["Студент","Задание 1","Задание 2","Задание 3","Сумма из 15","Сдано из 3"],
    [34,20,20,20,21,21],data.totals.map(row=>[...row,null,null]),
    "Пустая ячейка означает, что сдачи нет. Ноль считается сдачей.");
  r("F6:G"+end).formulas = data.totals.map((_,i)=>[
    "=SUM(C"+(i+6)+":E"+(i+6)+")","=COUNT(C"+(i+6)+":E"+(i+6)+")"]);
  r("C6:G"+end).format.horizontalAlignment="center";
  r("F6:G"+end).format.font={...font,bold:true};
  sheet("История","Attempts","История сдач и переоценок",
    ["Выгрузка","Студент","Задание","Попытка","Балл","Запись","Файл","Запуск"],
    [18,28,20,17,15,22,53,35],data.log);
} else {
  const end=data.grades.length+5;
  const r=sheet("Оценки","Grades","Проверка работ",
    ["Имя файла","Проверяющий","Рецензент","Итог (0–5)","Комментарий арбитра"],
    [49,21,18,17,84],data.grades);
  r("C6:E"+end).format.horizontalAlignment="center";
  r("E6:E"+end).format.font={...font,bold:true};
  r("C6:D"+end).conditionalFormats.addCustom("=$C6<>$D6",{fill:"#FFE7AC"});
  sheet("Наставник","Mentor","Советы студентам",
    ["Имя файла","Что попробовать","Вопрос для самопроверки"],[49,63,58],data.mentor);
  sheet("Методист","Topics","Разбор ошибок",
    ["Тема","Работы","Наблюдение","Упражнение на занятии"],[29,49,52,56],data.topics,
    data.topics.length ? "Одна работа может встречаться в нескольких темах." : "Ошибок для разбора не выявлено.");
}
book.recalculate();
if (process.env.GRADES_PREVIEW) {
  for (const {name,id,range} of views) {
    const png = await book.render({sheetName:name,range,scale:0.7,format:"png"});
    await writeFile(process.env.GRADES_PREVIEW+id+".png",new Uint8Array(await png.arrayBuffer()));
  }
}
const output = await SpreadsheetFile.exportXlsx(book);
await writeFile(process.argv[2],output.data,{flag:"wx"});
