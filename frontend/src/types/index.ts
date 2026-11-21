export interface Point {
  x: number;
  y: number;
}

export interface Shape {
  id: string;
  type: 'rect' | 'circle' | 'line' | 'text' | 'freehand';
  points: Point[];
  color: string;
  strokeWidth: number;
}

export interface Project {
  id: string;
  name: string;
  pdfUrl: string;
  createdAt: string;
  updatedAt: string;
}