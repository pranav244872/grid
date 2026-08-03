export default function Stars({ rating, size = 13 }) {
  const stars = [];
  for (let i = 1; i <= 5; i++) {
    const full = rating >= i - 0.25;
    const half = !full && rating >= i - 0.75;
    stars.push(
      <span key={i} style={{ fontSize: size, color: full || half ? "#f9a825" : "#d0d0d0" }}>
        {full ? "★" : half ? "⯨" : "☆"}
      </span>
    );
  }
  return <span>{stars}</span>;
}
